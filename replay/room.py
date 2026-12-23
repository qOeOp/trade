"""Room for replays in the Docker engine's memory (`replay.room`): the memory limits of the replays every process on
this host runs (#5662, #5920). A replay's stages run one after another, each limited to its replay's limit, so a replay
holds a reservation of that limit while it runs: line history's segments (replay.history) and every other sealed
replay (replay.entry.admitted: explorations, prechecks, research runs, reproductions) take theirs from the same files,
so several research sessions and line histories on one engine never hold more than its memory.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import contextlib
import fcntl
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.parse import urlsplit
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


READ = 20.0  # seconds one request to the engine may take
REPLAYS = "/replay-"  # how the engine lists the containers of replays (replay.entry.container_name, replay.analysis)
READERS = 16


class _Unix(http.client.HTTPConnection):
    """A connection to the engine's socket."""

    def __init__(self, path: str):
        super().__init__("localhost", timeout=READ)
        self.unix = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.unix)


def _get(host: str, path: str):
    """What the engine at `host` (unix:// or tcp://, as DOCKER_HOST names it) answers a GET of `path`; None when it
    has none (a container that ended since it was listed)."""
    url = urlsplit(host)
    if url.scheme == "unix":
        connection = _Unix(url.path)
    elif url.scheme == "tcp":
        connection = http.client.HTTPConnection(url.hostname, url.port, timeout=READ)
    else:
        raise ValueError(f"Docker host {host!r} is neither a socket nor a TCP address")
    with contextlib.closing(connection):
        connection.request("GET", path)
        answer = connection.getresponse()
        body = answer.read()
        if answer.status == 404:
            return None
        if answer.status != 200:
            raise ValueError(f"the Docker engine answered {path} with {answer.status}")
        return json.loads(body)


def _holds(stats) -> int:
    """What a container holds by its one-shot stats, as `docker stats` counts it: without the inactive page cache."""
    memory = (stats or {}).get("memory_stats") or {}
    cache = memory.get("stats") or {}
    return max(0, int(memory.get("usage", 0)) - int(cache.get("inactive_file", cache.get("total_inactive_file", 0))))


def engine_memory() -> tuple[int, int]:
    """The bytes the Docker engine has (MemTotal: the VM's on Docker Desktop, the host's on Linux) and what its
    running containers other than replays' hold now; (0, 0) when Docker does not answer. Replays' containers
    (REPLAYS) are left out: their reservations count them by their limits. Read from the engine's API in one-shot
    form, each container's at once (#6189): `docker stats` waits two seconds for a CPU sample nobody reads and asks
    for /events, which docker-api refuses."""
    try:
        host = os.environ.get("DOCKER_HOST") or subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, text=True,
            check=True, timeout=READ).stdout.strip()
        total = int(_get(host, "/info")["MemTotal"])
        others = [row["Id"] for row in _get(host, "/containers/json")
                  if not any(name.startswith(REPLAYS) for name in row["Names"])]
        with ThreadPoolExecutor(max_workers=READERS) as readers:
            return total, sum(readers.map(
                lambda found: _holds(_get(host, f"/containers/{found}/stats?stream=false&one-shot=true")), others))
    except (OSError, subprocess.SubprocessError, http.client.HTTPException, ValueError, LookupError, TypeError,
            AttributeError):
        return 0, 0


class Reservations:
    """Each running replay holds one file, `segment-<token>` in the lock directory (`folder`), holding its limit and
    flocked by its holder, so it goes with the process that held it; one more lock, `segments`, makes each look and
    each new file one step. What the engine has and its other containers hold is read at each look that finds a
    reservation held (`memory`), never kept: a kept reading went stale while replays ran back to back, and a failed
    one made every later replay wait (#6186). A replay that found no room waits in arrival order: it holds a `ticket`, `wait-<time>-<token>`,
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
        other containers hold now and MARGIN, or while none is held (the engine is not read then); None otherwise, and
        nothing is held. A read Docker did not answer leaves no room beside those held."""
        with open(self.folder / "segments", "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            mine = None if ticket is None else Path(ticket.name).name
            if any(mine is None or name < mine for name in self._live("wait-*") if name != mine):
                return None
            held = sum(int(text) for text in self._live("segment-*").values())
            if held:
                total, other = memory()
                if held + need > total - other - MARGIN:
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
