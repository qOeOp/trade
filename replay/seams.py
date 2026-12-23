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


def _remove(name: str) -> bool:
    """Whether the kernel killed the named container at its memory limit; it is removed (stopped if running). A
    Docker client that fails or hangs reads as no: the stage's own exit code or exception stands.

    Docker's OOMKilled alone misses kills: on a hosted runner (Docker 29.4.2, containerd 2.4.2, cgroup v2) 18 of 120
    stages killed at a 64m limit ended with exit code 137 and OOMKilled false, still false 2 s later (#5105). Nothing
    in the product SIGKILLs a stage's container while its client waits (its own stops remove it, and replay.watchdog
    acts only once this process is gone), so an exited container's 137 is a kill at its limit too; an operator's
    `docker stop` (python as PID 1 ignores SIGTERM) reads the same way."""
    try:
        state = subprocess.run(["docker", "inspect", "--format", "{{.State.OOMKilled}} {{.State.Status}} "
                                "{{.State.ExitCode}}", name], capture_output=True, text=True, check=False, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        state = None
    with suppress(OSError, subprocess.TimeoutExpired):
        _stop(name)
    if state is None or state.returncode != 0:
        return False
    oom_killed, status, exit_code = (state.stdout.split() + ["", "", ""])[:3]
    return oom_killed == "true" or (status == "exited" and exit_code == "137")


REAP_SECONDS = 10.0  # at most for a killed client's exit, and for each output copy's end once the client ended


class _Interrupts:
    """SIGINT and SIGTERM while one stage's client runs, on the main thread (elsewhere this process's handlers run
    there, not here): each is held, and `deliver`, called only from this module's own wait, hands the first to the
    handler that was in force, so that its exception never leaves Popen's waits or a stop half done (#6065). The
    handlers are restored on exit, and a signal held then is handed over unless one already was: later ones ask
    for the stop the first began."""

    def __enter__(self) -> _Interrupts:
        self.held: list[int] = []
        self.previous: dict[int, object] = {}
        self.delivered = False
        if threading.current_thread() is threading.main_thread():
            for number in (signal.SIGINT, signal.SIGTERM):
                self.previous[number] = signal.signal(number, lambda number, frame: self.held.append(number))
        return self

    def deliver(self) -> None:
        if self.held:
            number, self.delivered = self.held[0], True
            self.held.clear()
            _hand(number, self.previous[number])

    def __exit__(self, kind, value, traceback) -> None:
        for number, handler in self.previous.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)  # type: ignore[arg-type]
        if self.held and not self.delivered:  # as after a timeout's stop
            _hand(self.held[0], self.previous[self.held[0]])


def _hand(number: int, handler) -> None:
    """Act on signal `number` as `handler`, a value signal.signal returned, would have."""
    if callable(handler):
        handler(number, None)
    elif handler != signal.SIG_IGN:  # SIG_DFL, or a handler not set from Python
        signal.signal(number, signal.SIG_DFL)
        signal.raise_signal(number)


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


ABANDONED: set[str] = set()  # stage containers given up (`abandon`) whose _run is still waiting


def abandon(name: str) -> None:
    """Stop waiting for the stage container `name`: its _run kills and reaps its client and removes the container
    as on an interrupt, and raises KeyboardInterrupt (a stopped history test's segment whose client outlived its
    removals: replay.history._Stages.stop, #6070)."""
    ABANDONED.add(name)


def _wait(client: subprocess.Popen, command: list[str], timeout: float | None, interrupts: _Interrupts) -> int:
    """The client's exit code, waited for in short sleeps, between which a held signal is acted on; TimeoutExpired
    once `timeout` seconds pass, KeyboardInterrupt once its container is abandoned."""
    end, delay, name = None if timeout is None else time.monotonic() + timeout, 0.001, _name(command)
    while (code := _reaped(client)) is None:
        interrupts.deliver()
        if name in ABANDONED:
            raise KeyboardInterrupt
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
    `stderr`. A SIGINT or SIGTERM reaches the handler in force only at the wait (_Interrupts): the client is then
    killed and reaped, its output copied and its container removed before the handler's exception leaves here,
    each within a bounded time, whatever other signals arrive."""
    name, code = _name(command), None
    failures: list[Exception] = []
    with _Interrupts() as interrupts:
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
            code = _wait(client, command, timeout, interrupts)
        finally:
            try:
                _end(client, copies, failures)
            finally:
                killed = name is not None and _remove(name)
                ABANDONED.discard(name)  # type: ignore[arg-type]
    if killed:
        raise MemoryLimit(code)
    if failures:
        raise failures[0]
    return code


def _stop(name: str) -> None:
    """Stop (kill) and remove the named container; killing the docker client alone leaves it running. A stage
    whose client still runs then reads it as gone (`_remove`: not killed at its memory limit)."""
    subprocess.run(["docker", "rm", "--force", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=False, timeout=60)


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
    stop: Callable[[str], None]
    watch: Callable[..., Callable[[], None]]
    inputs: Callable[..., object]  # a stage's market export mount source (runtime.inputs.mounted)
    memory: Callable[[], tuple[int, int]]  # the engine's memory and what its containers hold (replay.room)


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
