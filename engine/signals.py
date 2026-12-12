"""Paper and Live own SIGINT/SIGTERM so native node shutdown cannot bypass their own stop (Paper's checkpoint drain,
Live's interruption that keeps positions and their stops).

The module entry point blocks before importing Nautilus or starting any worker. Workers inherit
that mask; one Python thread consumes the signals synchronously, without invoking Tokio's
process handlers, and hands each to the runner's `request_stop`.
"""

from __future__ import annotations

import contextlib
import functools
import os
import signal
import threading
from pathlib import Path


SIGNALS = {signal.SIGINT, signal.SIGTERM}
WAKE = signal.SIGUSR1
BLOCKED = SIGNALS | {WAKE}
# The Paper runner's exit status once the kernel killed it at its container's memory limit (paper.runs reads it):
# Docker's State.OOMKilled alone misses such kills (#5107).
MEMORY_LIMIT_EXIT = 4
MEMORY_EVENTS = Path("/sys/fs/cgroup/memory.events")  # the container's own cgroup (v2, private cgroup namespace)


def supervise() -> None:
    """Fork the Paper runner under a small parent, its container's PID 1, which outlives a kill at the memory limit.

    On a GitHub-hosted runner (Docker 29.4.2, containerd 2.4.2, cgroup v2) 27 of 120 containers the kernel killed at
    a 64m limit read State.OOMKilled false, with no Docker `oom` event either; under this parent all 120 read the kill
    (#5107). The kernel kills the largest process of the cgroup, the runner, not this parent: the parent then reads
    its cgroup's `oom_kill` count and exits MEMORY_LIMIT_EXIT. A kill from outside (`docker kill`, the stop timeout of
    `paper stop` or of a Docker or host restart) kills the parent itself, which still ends in 137. SIGTERM and SIGINT
    are passed on to the runner; its own exit status is kept, except MEMORY_LIMIT_EXIT, which reads 1 so that only
    this parent says it. Returns in the runner, its signals blocked (`block`); never in the parent."""
    # Blocked across the fork, so a stop that arrives before the parent's forwarding handlers exist waits for them
    # rather than killing the parent and leaving the runner, which blocks them, an orphan that never ends.
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
    child = os.fork()
    if child == 0:
        block()
        return
    for number in SIGNALS:
        signal.signal(number, functools.partial(_forward, child))
    signal.pthread_sigmask(signal.SIG_SETMASK, previous)
    _, status = os.waitpid(child, 0)
    if os.WIFSIGNALED(status):
        killed = os.WTERMSIG(status)
        os._exit(MEMORY_LIMIT_EXIT if killed == signal.SIGKILL and _oom_kills() else 128 + killed)
    code = os.WEXITSTATUS(status)
    os._exit(1 if code == MEMORY_LIMIT_EXIT else code)


def _forward(child: int, number: int, _frame) -> None:
    with contextlib.suppress(ProcessLookupError):  # the runner already ended
        os.kill(child, number)


def _oom_kills() -> int:
    """The kernel's count of processes it killed at this cgroup's memory limit; 0 where none can be read (cgroup v1,
    another platform)."""
    try:
        return int(dict(line.split() for line in MEMORY_EVENTS.read_text().splitlines()).get("oom_kill", 0))
    except (OSError, ValueError):
        return 0


def block():
    return signal.pthread_sigmask(signal.SIG_BLOCK, BLOCKED)


class Signals:
    def __init__(self, request_stop):
        self.request_stop = request_stop
        self.finished = threading.Event()
        self.previous = None
        self.thread = threading.Thread(target=self.receive, name="runner-signals", daemon=True)

    def __enter__(self):
        self.previous = block()
        self.thread.start()
        return self

    def receive(self) -> None:
        # A private blocked wake signal makes sigwait portable to macOS, which has
        # no sigtimedwait. The receiver exits only after consuming that wake, even
        # if another SIGTERM arrives while close() is running.
        while True:
            received = signal.sigwait(BLOCKED)
            if received == WAKE:
                if self.finished.is_set():
                    return
            elif not self.finished.is_set():
                self.request_stop(signal.Signals(received).name)

    def __exit__(self, *_):
        self.finished.set()
        signal.pthread_kill(self.thread.ident, WAKE)  # to the receiver alone: another thread may not block WAKE
        self.thread.join()
        signal.pthread_sigmask(signal.SIG_SETMASK, self.previous)
