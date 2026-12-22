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
from pathlib import Path
import subprocess
import sys
import threading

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


def _run(command: list[str], stdout, stderr, timeout: float | None) -> int:
    """Run one container to its end, handing its output to `stdout` and `stderr` (each with write(bytes)) as
    it arrives; subprocess.TimeoutExpired once `timeout` seconds pass, and any exception kills the client. A
    container the command keeps is removed afterwards, and MemoryLimit raised when it ended at its memory limit;
    otherwise a failed write of its output is raised. A client that cannot start is exit code 127, its error in
    `stderr`."""
    name, code = _name(command), None
    failures: list[Exception] = []
    try:
        client = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        stderr.write(str(exc).encode("utf-8", errors="replace"))
        return 127
    try:
        with client as process:
            copies = [threading.Thread(target=_copy, args=(*pair, failures), daemon=True)
                      for pair in ((process.stdout, stdout), (process.stderr, stderr))]
            for copy in copies:
                copy.start()
            try:
                code = process.wait(timeout)
            except BaseException:
                process.kill()
                raise
            finally:
                for copy in copies:
                    copy.join()
    finally:
        killed = name is not None and _remove(name)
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
