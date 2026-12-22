"""Room for replays in the Docker engine's memory (`replay.room`): the memory limits of the replays every process on
this host runs (#5662, #5920). A replay's stages run one after another, each limited to its replay's limit, so a replay
holds a reservation of that limit while it runs: line history's segments (replay.history) and every other sealed
replay (replay.entry.admitted: explorations, prechecks, research runs, reproductions) take theirs from the same files,
so several research sessions and line histories on one engine never hold more than its memory.
"""

from __future__ import annotations

from collections.abc import Callable
import contextlib
import fcntl
from pathlib import Path
import subprocess
import time
import uuid

from ledger import db
from runtime import container
from shared import locks

# Docker's own memory beside its containers' (the engine, the VM kernel on Docker Desktop), kept free of replays.
MARGIN = 2**30
POLL = 10.0  # seconds between looks at the host's reservations while a replay waits for room in them


def folder(ledger: db.LedgerProfile) -> Path:
    """The directory of the replays' locks (shared.locks): TRADE_LOCKS when set (compose's mcp, whose ledger service
    directory is mounted read-only and whose every replay runs in its one container), else the ledger service's own."""
    return locks.directory(ledger.service_root / "locks")


def engine_memory() -> tuple[int, int]:
    """The bytes the Docker engine has (`docker info` MemTotal: the VM's on Docker Desktop, the host's on Linux) and
    what its running containers hold now (`docker stats`); (0, 0) when Docker does not answer them."""
    try:
        total = subprocess.run(["docker", "info", "--format", "{{.MemTotal}}"], capture_output=True, text=True,
                               check=True, timeout=60).stdout
        usage = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}"], capture_output=True,
                               text=True, check=True, timeout=60).stdout
        return int(total), sum(container.size_bytes(line.split("/")[0]) for line in usage.splitlines() if line.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0, 0


class Reservations:
    """Each running replay holds one file, `segment-<token>` in the lock directory (`folder`), holding its limit and
    flocked by its holder, so it goes with the process that held it; one more lock, `segments`, makes each look and
    each new file one step. That lock's file keeps what the engine had and its containers held when last read with no
    reservation held (`memory`): read later, the containers of running replays, already counted by their limits,
    would count twice. A replay that found no room waits in arrival order: it holds a `ticket`, `wait-<time>-<token>`,
    flocked the same way, and no reservation is taken past an earlier live ticket, so a line history whose segments
    end and start one after another does not keep a waiting replay out (#5920)."""

    def __init__(self, ledger: db.LedgerProfile):
        self.folder = folder(ledger)

    def ticket(self) -> object:
        """A held place in the queue of waiting replays, after every one taken before it (release it with
        `release`)."""
        handle = open(self.folder / f"wait-{time.time_ns():020d}-{uuid.uuid4().hex}", "w")  # noqa: SIM115
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        return handle

    def take(self, need: int, memory: Callable[[], tuple[int, int]], ticket=None) -> object | None:
        """A held reservation of `need` bytes (release it with `release`) while no live ticket is earlier than
        `ticket` (any, without one) and those held on the host and `need` fit in the engine's memory less what its
        other containers hold and MARGIN, or while none is held; None otherwise, and nothing is held."""
        with open(self.folder / "segments", "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            mine = None if ticket is None else Path(ticket.name).name
            if any(mine is None or name < mine for name in self._live("wait-*") if name != mine):
                return None
            held = sum(int(text) for text in self._live("segment-*").values())
            lock.seek(0)
            read = lock.read().split()
            if held and len(read) == 2:
                total, other = map(int, read)
            else:
                total, other = memory()
                lock.seek(0)
                lock.truncate()
                lock.write(f"{total} {other}")
                lock.flush()
            if held and held + need > total - other - MARGIN:
                return None
            handle = open(self.folder / f"segment-{uuid.uuid4().hex}", "w")  # noqa: SIM115 (held until release)
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            handle.write(str(need))
            handle.flush()
            return handle

    def held(self) -> int:
        """The bytes the running replays' reservations hold."""
        return sum(int(text) for text in self._live("segment-*").values())

    def _live(self, pattern: str) -> dict[str, str]:
        """The files of `pattern` whose holder runs, by name, with their text; a file whose holder ended is
        removed."""
        found = {}
        for path in sorted(self.folder.glob(pattern)):
            try:
                with open(path) as reserved:
                    try:
                        fcntl.flock(reserved.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    except BlockingIOError:
                        found[path.name] = reserved.read()
                    else:
                        path.unlink(missing_ok=True)
            except FileNotFoundError:  # released while listed
                continue
        return found

    @staticmethod
    def release(handle) -> None:
        with contextlib.closing(handle):
            Path(handle.name).unlink(missing_ok=True)
