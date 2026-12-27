"""Temporary directories removed when the process that made them ends, however it ends (`guard`, `release`).

A command removes its fresh market export and membership directory in a `finally`, but a SIGKILL (a host's Stop of
the process group, #4559) or the end of a Docker Desktop VM runs none, and on a host checkout nothing sweeps its
TMPDIR afterwards (mcp_service/sweep.py sweeps the service's own at its start): 240 exports, 56 GiB, were left in one
macOS temporary directory (#5902). `guard` starts `python -m shared.leftovers` in a session of its own, holding the
read end of a pipe whose write end only this process holds (file descriptors are not inherited); at the end of its
input, when `release` closes the pipe or the process ends, it removes the directory. A process killed between making
the directory and guarding it still leaves it.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

_held: dict[str, int] = {}  # each guarded path's pipe write end
_lock = threading.Lock()


def guard(key: Path | str) -> None:
    """Remove the directory `key` once this process releases it or ends. The guard runs on as a grandchild: this
    process keeps no child of it, only the pipe's write end (a raw descriptor, not inherited), so ending without a
    release leaves nothing of it to wait for."""
    read, write = os.pipe()
    try:
        starter = subprocess.Popen([sys.executable, "-m", __name__, str(key)], stdin=read,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                                   cwd=Path(__file__).resolve().parents[1])
    except BaseException:
        os.close(write)
        raise
    finally:
        os.close(read)
    starter.wait()  # it forks the guard and ends at once
    with _lock:
        _held[str(key)] = write


def end(key: Path | str) -> None:
    """End the guard of `key`: it does its removal now."""
    with _lock:
        write = _held.pop(str(key), None)
    if write is not None:
        os.close(write)


def release(path: Path) -> None:
    """Remove the directory `path` now, and end its guard."""
    shutil.rmtree(path, ignore_errors=True)
    end(path)


def clear(variable: str) -> None:
    """At a service's start, when it runs no command yet: remove the directory the environment variable names, if set,
    with what a stopped service left in it, whose guards ended with its container."""
    if place := os.environ.get(variable):
        shutil.rmtree(place, ignore_errors=True)


def main(argv: list[str]) -> int:
    if os.fork():  # the starter ends, and the guard goes on as its child
        os._exit(0)
    sys.stdin.buffer.read()
    for path in argv:
        shutil.rmtree(path, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
