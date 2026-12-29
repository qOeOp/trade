"""Private native Redis persistence for Live; venue reconciliation owns recovery.

This is process custody, not a snapshot or an alternative account ledger. A resumed start of an armed run
(engine.live) and reconciliation reopen the retained cache; only a run's first start opens a new one.
"""

from __future__ import annotations

from concurrent.futures import Future
import contextlib
import os
from pathlib import Path
import signal
import subprocess
import threading
import time

from engine import redis_child
from engine.live_errors import LiveRefusal as Refusal

STALL_SECONDS = 30  # without a confirmed write for this long the cache has failed; as Paper's (engine.paper_redis)


class LiveCache:
    """One loopback-only Redis child with persistent native AOF bytes."""

    def __init__(self, output: Path, *, resume: bool):
        self.failure: str | None = None
        self.late: tuple[float, Future] | None = None  # when the probe without an answer yet began, and its repeat's answer
        self.closed = False
        self.root = output / "native-cache"
        if resume and not (self.root / "appendonlydir").is_dir():
            raise Refusal("LIVE_CACHE_MISSING", "a resumed start or reconciliation needs the retained native cache")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        self.log = (output / "native-cache.log").open("ab")
        try:
            self.process, self.port = redis_child.start(self.root, [
                "--protected-mode", "yes", "--appendonly", "yes", "--appendfsync", "always",
                # A never-ending run: Redis rewrites the AOF once it doubles past 64 MB, so the expired health
                # probes and superseded values stop growing the file (design §3.9). Nautilus's own lists stay whole.
                "--save", "", "--auto-aof-rewrite-percentage", "100", "--auto-aof-rewrite-min-size", "64mb"], self.log)
        except FileNotFoundError:
            self.log.close()
            raise Refusal("LIVE_CACHE_RUNTIME", "the pinned runtime has no native Redis executable") from None
        try:
            if not redis_child.ready(self.process, self.port):
                raise Refusal("LIVE_CACHE_UNAVAILABLE", "the native cache did not become ready; originals retained")
            self.config = redis_child.config(self.port)
            self.settle()
        except BaseException:
            try:
                self.close()
            except Refusal as closing:  # the reason it never opened stays the refusal; a child left running does not
                if closing.code != "LIVE_CACHE_HEALTH":
                    raise
            raise

    def _persistence(self, timeout: float) -> None:
        info = redis_child.command(self.port, "INFO", "persistence", timeout=timeout)
        if not isinstance(info, bytes):
            raise OSError("native cache did not return persistence state")
        fields = dict(line.split(b":", 1) for line in info.splitlines() if b":" in line)
        if fields.get(b"aof_enabled") != b"1" or fields.get(b"aof_last_write_status") != b"ok":
            raise OSError("native cache AOF is not writable")

    def _probe(self, timeout: float) -> None:
        self._persistence(timeout)
        if redis_child.command(self.port, "CONFIG", "GET", "appendfsync", timeout=timeout) != [b"appendfsync", b"always"]:
            raise OSError("native cache durable-write mode changed")
        if redis_child.command(self.port, "SET", "trade-live-health", "1", "PX", "1000", timeout=timeout) != b"OK":
            raise OSError("native cache write barrier failed")
        self._persistence(timeout)

    def _repeat(self, answer: Future) -> None:
        try:
            self._probe(STALL_SECONDS)
        except BaseException as exc:
            answer.set_exception(exc)
        else:
            answer.set_result(None)

    def health(self) -> bool:
        """Whether Redis confirms a durable write now. False while its answer is late: the child lives and has refused
        nothing, but a command has had no reply within a second (a disk that stalls holds the fsync before each reply).
        The probe is then repeated on a thread of its own, so that the node goes on, and its answer decides.
        Any other failure, and STALL_SECONDS without an answer, is latched: it cannot silently recover during trading.

        Redis acknowledges SET after appendfsync=always. The expiring key is only
        a storage probe; it carries no account or strategy facts. This observes
        the backend now, not completeness of arbitrary earlier native writes.
        """
        if self.failure is not None:
            raise Refusal("LIVE_CACHE_HEALTH", self.failure)
        try:
            if self.process.poll() is not None:
                raise OSError("native cache process exited")
            if self.late is None:
                began = time.monotonic()
                try:
                    self._probe(1)
                except TimeoutError:
                    self.late = began, Future()
                    threading.Thread(target=self._repeat, args=(self.late[1],), daemon=True).start()
            if self.late is not None:
                began, answer = self.late
                if answer.done():
                    answer.result()
                    self.late = None
                elif time.monotonic() - began >= STALL_SECONDS:
                    raise TimeoutError
            if self.process.poll() is not None:
                raise OSError("native cache process exited")
            return self.late is None
        except (OSError, ValueError, TypeError) as exc:
            self.failure = f"native persistence is unavailable ({type(exc).__name__}); execution remains unresolved"
            raise Refusal("LIVE_CACHE_HEALTH", self.failure) from None

    def settle(self) -> None:
        """Wait for a late answer: return once a durable write is confirmed, or refuse as health does."""
        while not self.health():
            time.sleep(0.05)

    def close(self) -> None:
        if self.closed:
            if self.failure is not None:
                raise Refusal("LIVE_CACHE_HEALTH", self.failure)
            return
        with contextlib.suppress(Refusal):  # Stop the owned child even when health is already latched failed.
            self.settle()
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                # Never SIGKILL a native persistence writer merely to make shutdown pass.
                self.log.close()
                self.failure = "native cache shutdown timed out; originals retained"
                raise Refusal("LIVE_CACHE_STOP", "native cache shutdown is unresolved; originals retained") from None
        self.log.close()
        self.closed = True
        if self.process.returncode != 0:
            self.failure = "native cache exited unsuccessfully; originals retained"
        if self.failure is not None:
            raise Refusal("LIVE_CACHE_HEALTH", self.failure)
