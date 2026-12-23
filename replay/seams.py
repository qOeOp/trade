"""The places replay starts containers: the isolated stage command (`runtime.container_command`),
running and stopping a named container, the engine's memory (replay.room.engine_memory), and the watch that seals a trial whose process was killed
(`replay.watchdog`).

`current` holds the implementations in force; tests swap them with `use(...)` (stand-in containers).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from replay import room
from runtime import container, inputs as runtime_inputs


def _copy(pipe, sink, failures: list[Exception]) -> None:
    """Drain `pipe` into `sink`. After a failed write (kept in `failures`) it only drains, so that the container
    never blocks on a full pipe."""
    failed = False
    for chunk in iter(lambda: pipe.read1(1 << 16), b""):
        if not failed:
            try:
                sink.write(chunk)
            except Exception as exc:  # noqa: BLE001 (raised by _run once the container ended)
                failures.append(exc)
                failed = True


class MemoryLimit(Exception):
    """The kernel killed a stage's container at its memory limit (runtime.container.container_command)."""

    def __init__(self, exit_code: int):
        super().__init__(f"killed at its memory limit, exit code {exit_code}")
        self.exit_code = exit_code


def _name(command: list[str]) -> str | None:
    """The container a `docker run` command names and keeps after it exits (no --rm); None otherwise."""
    if "--rm" in command or "--name" not in command:
        return None
    return command[command.index("--name") + 1]


def state(name: str) -> tuple[str, bool]:
    """(the named container's status, whether the kernel killed it at its memory limit); ("", False) when there is
    none.

    Docker's OOMKilled alone misses kills: on a hosted runner (Docker 29.4.2, containerd 2.4.2, cgroup v2) 18 of 120
    stages killed at a 64m limit ended with exit code 137 and OOMKilled false, still false 2 s later (#5105). Nothing
    in the product SIGKILLs a stage's container while its client waits (its own stops remove it, and replay.watchdog
    acts only once this process is gone), so an exited container's 137 is a kill at its limit too; an operator's
    `docker stop` (python as PID 1 ignores SIGTERM) reads the same way."""
    found = subprocess.run(["docker", "inspect", "--format", "{{.State.OOMKilled}} {{.State.Status}} "
                            "{{.State.ExitCode}}", name], capture_output=True, text=True, check=False, timeout=60)
    oom_killed, status, exit_code = ((found.stdout if found.returncode == 0 else "").split() + ["", "", ""])[:3]
    return status, oom_killed == "true" or (status == "exited" and exit_code == "137")


REMOVE_AFTER = (1.0, 4.0)  # seconds before each further attempt to remove a container


def _remove(name: str, cut: bool) -> bool:
    """Whether the kernel killed the named container at its memory limit; it is removed (stopped if running), again
    after a failed removal. `cut`: its docker client was killed, perhaps before Docker had created the container, so
    one not there yet is looked for again too (#6070). A Docker client that fails or hangs reads as no: the stage's
    own exit code or exception stands."""
    status, killed = "", False
    with suppress(OSError, subprocess.TimeoutExpired):
        status, killed = state(name)
    for after in (*REMOVE_AFTER, None):
        try:
            why = _stop(name)
        except (OSError, subprocess.TimeoutExpired) as exc:
            why = f"{type(exc).__name__}: {exc}"
        if after is None or (why is None and (status or not cut)):
            break
        time.sleep(after)
        with suppress(OSError, subprocess.TimeoutExpired):
            status = state(name)[0]
    if why is not None:
        print(f"container {name} could not be removed: {why}", file=sys.stderr)
    return killed


REAP_SECONDS = 10.0  # at most for a killed client's exit, and for each output copy's end once the client ended


class Stop:
    """The stop of the stages one command runs (`stopping`): its first SIGINT or SIGTERM, or `ask`, the caller's own
    (a history test whose main thread raised). Each running stage, on any thread, sees it at its own wait, where its
    client is killed and reaped and its container removed (_run); no further one starts. While the main thread runs a
    stage a signal is only noted, so that no exception leaves Popen's waits or a removal half done (#6065);
    elsewhere it raises KeyboardInterrupt there. Later signals ask for the stop the first began."""

    def __init__(self) -> None:
        self.asked, self.signal, self.noting = False, None, False  # plain values: a handler may take no lock

    def ask(self) -> None:
        self.asked = True

    def check(self) -> None:
        if self.asked:
            raised = KeyboardInterrupt()
            raised.signal = self.signal  # type: ignore[attr-defined]
            raise raised

    def _signalled(self, number, frame) -> None:
        if not self.asked:
            self.asked, self.signal = True, number
            if not self.noting:
                self.check()

    @contextmanager
    def stage(self) -> Iterator[None]:
        """Around one stage, or a step on the main thread that no signal may cut short; one that ended while the stop
        was asked reads as interrupted."""
        self.check()
        main = threading.current_thread() is threading.main_thread()
        if main:
            self.noting = True
        try:
            yield
        finally:
            if main:
                self.noting = False
            self.check()


_stop_of: Stop | None = None  # the outermost `stopping` block's


@contextmanager
def stopping() -> Iterator[Stop]:
    """The block whose stages one stop ends, the outermost one's inside another. On the main thread SIGINT (unless
    ignored) and SIGTERM ask for it (#4219), and a SIGTERM leaves as SystemExit(143); the caller's handlers are restored
    after. A process runs one such command at a time."""
    global _stop_of
    if _stop_of is not None:
        yield _stop_of
        return
    stop = _stop_of = Stop()
    previous = {}
    if threading.current_thread() is threading.main_thread():
        previous = {number: signal.signal(number, stop._signalled) for number in (signal.SIGTERM, signal.SIGINT)
                    if number == signal.SIGTERM or signal.getsignal(number) != signal.SIG_IGN}
    try:
        yield stop
    except KeyboardInterrupt as exc:
        if terminated(exc):
            raise SystemExit(128 + signal.SIGTERM) from None
        raise
    finally:
        for number, handler in previous.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
        _stop_of = None


def terminated(exc: BaseException) -> bool:
    """Whether `exc` is the KeyboardInterrupt of a stop that SIGTERM asked for."""
    return type(exc) is KeyboardInterrupt and getattr(exc, "signal", None) == signal.SIGTERM


def run(command: list[str], stdout, stderr, timeout: float | None) -> int:
    """Run one stage container to its end (`Seams.run`) under the command's stop."""
    with stopping() as stop, stop.stage():
        return current.run(command, stdout, stderr, timeout)


def _reaped(client: subprocess.Popen) -> int | None:
    """The client's exit code once it ended, reaped here without Popen's own waits, whose lock an exception raised
    by a signal handler can leave held (#6065)."""
    if client.returncode is None:
        try:
            pid, status = os.waitpid(client.pid, os.WNOHANG)
        except ChildProcessError:  # reaped elsewhere: its status is lost, as Popen reads it
            pid, status = client.pid, 0
        if pid == client.pid:
            client.returncode = os.waitstatus_to_exitcode(status)
    return client.returncode


def _wait(client: subprocess.Popen, command: list[str], timeout: float | None) -> int:
    """The client's exit code, waited for in short sleeps, between which the command's stop is seen; TimeoutExpired
    once `timeout` seconds pass."""
    end, delay = None if timeout is None else time.monotonic() + timeout, 0.001
    while (code := _reaped(client)) is None:
        if _stop_of is not None:
            _stop_of.check()
        if end is not None and time.monotonic() >= end:
            raise subprocess.TimeoutExpired(command, timeout)  # type: ignore[arg-type]
        time.sleep(delay)
        delay = min(delay * 2, 0.1)
    return code


def _end(client: subprocess.Popen, copies: list[threading.Thread], failures: list[Exception]) -> None:
    """Kill the client unless it ended and reap it, then let each output copy end, each within REAP_SECONDS. A copy
    still running then is a failure, and its pipe stays open for it."""
    if _reaped(client) is None:
        with suppress(ProcessLookupError):
            os.kill(client.pid, signal.SIGKILL)
        end = time.monotonic() + REAP_SECONDS
        while _reaped(client) is None and time.monotonic() < end:
            time.sleep(0.01)
    for copy, pipe in zip(copies, (client.stdout, client.stderr), strict=True):
        copy.join(REAP_SECONDS)
        if copy.is_alive():
            failures.append(OSError(f"the container's output was still being copied {REAP_SECONDS:g} s after its "
                                    "client ended"))
        elif pipe is not None:
            pipe.close()


def _run(command: list[str], stdout, stderr, timeout: float | None) -> int:
    """Run one container to its end, handing its output to `stdout` and `stderr` (each with write(bytes)) as
    it arrives; subprocess.TimeoutExpired once `timeout` seconds pass, and any exception kills the client. A
    container the command keeps is removed afterwards, and MemoryLimit raised when it ended at its memory limit;
    otherwise a failed write of its output is raised. A client that cannot start is exit code 127, its error in
    `stderr`. The command's stop (Stop) reaches it only at the wait: the client is then killed and reaped, its output
    copied and its container removed before KeyboardInterrupt leaves here, each within a bounded time."""
    name, code = _name(command), None
    failures: list[Exception] = []
    try:
        client = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        stderr.write(str(exc).encode("utf-8", errors="replace"))
        return 127
    copies = [threading.Thread(target=_copy, args=(*pair, failures), daemon=True)
              for pair in ((client.stdout, stdout), (client.stderr, stderr))]
    try:
        for copy in copies:
            copy.start()
        code = _wait(client, command, timeout)
    finally:
        try:
            _end(client, copies, failures)
        finally:
            killed = name is not None and _remove(name, cut=code is None)
    if killed:
        raise MemoryLimit(code)
    if failures:
        raise failures[0]
    return code


def _stop(name: str) -> str | None:
    """Stop (kill) and remove the named container; killing the docker client alone leaves it running. Why Docker did
    not, None once there is none. A stage whose client still runs then reads it as gone (`_remove`: not killed at its
    memory limit)."""
    done = subprocess.run(["docker", "rm", "--force", name], capture_output=True, text=True, check=False, timeout=60)
    if done.returncode == 0 or "No such container" in done.stderr:
        return None
    return done.stderr.strip() or f"exit code {done.returncode}"


WATCH_LOG = "watchdog.stderr.txt"  # beside each stage's <stage>.stderr.txt; not part of the capture


def _watch(ledger, trial_id: int, workdir: Path, names: list[str], table_hashes: bool) -> Callable[[], None]:
    """Start replay.watchdog over one trial in a session of its own, so that a SIGKILL of this process group does
    not reach it; returns what tells it the trial is sealed. The Docker clients do not inherit the pipe's write end
    (file descriptors are not inherited), so only this process's end closes it. Its stderr goes to WATCH_LOG in the
    trial's working directory, which is kept for diagnosis, so that a seal it could not make leaves its reason."""
    path = Path(workdir) / WATCH_LOG
    with open(path, "ab") as log:
        watcher = subprocess.Popen(
            [sys.executable, "-m", "replay.watchdog", json.dumps(ledger.as_json()), str(trial_id), str(workdir),
             "1" if table_hashes else "0", *names],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, start_new_session=True,
            cwd=Path(__file__).resolve().parents[1])

    def sealed() -> None:
        assert watcher.stdin is not None
        with suppress(OSError):
            watcher.stdin.write(b"d")
            watcher.stdin.close()
        with suppress(subprocess.TimeoutExpired):
            watcher.wait(60)
            with suppress(OSError):
                if path.stat().st_size == 0:  # a watch that had nothing to say leaves no file
                    path.unlink()
    return sealed


@dataclass(frozen=True)
class Seams:
    container_command: Callable[..., list[str]]
    run: Callable[[list[str], object, object, float | None], int]
    stop: Callable[[str], object]
    watch: Callable[..., Callable[[], None]]
    inputs: Callable[..., object]  # a stage's market export mount source (runtime.inputs.mounted)
    memory: Callable[[str], tuple[int, int, int]]  # the engine's memory and what is held on it (replay.room)


DEFAULT = Seams(container_command=container.container_command, run=_run, stop=_stop, watch=_watch,
                inputs=runtime_inputs.mounted, memory=room.engine_memory)
current = DEFAULT


@contextmanager
def use(**overrides) -> Iterator[Seams]:
    """Replace some implementations for the duration of the block (tests)."""
    global current
    previous = current
    current = replace(current, **overrides)
    try:
        yield current
    finally:
        current = previous
