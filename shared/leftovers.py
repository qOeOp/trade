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

from contextlib import suppress
from pathlib import Path
import shutil
import subprocess
import sys
import threading

_held: dict[str, subprocess.Popen] = {}
_lock = threading.Lock()


def guard(path: Path) -> None:
    """Remove `path` once this process releases it or ends."""
    watcher = subprocess.Popen([sys.executable, "-m", "shared.leftovers", str(path)], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                               cwd=Path(__file__).resolve().parents[1])
    with _lock:
        _held[str(path)] = watcher


def release(path: Path) -> None:
    """Remove `path` now, and end its guard."""
    shutil.rmtree(path, ignore_errors=True)
    with _lock:
        watcher = _held.pop(str(path), None)
    if watcher is not None:
        assert watcher.stdin is not None
        watcher.stdin.close()
        with suppress(subprocess.TimeoutExpired):  # a forked child holding the pipe keeps it until that child ends
            watcher.wait(timeout=10)


def main(argv: list[str]) -> int:
    sys.stdin.buffer.read()
    for path in argv:
        shutil.rmtree(path, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
