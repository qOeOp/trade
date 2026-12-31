"""Room for replays in the Docker engine's memory (`replay.room`): the replays every process on this engine runs never
reserve more than it has (docs/plans/replay-room-one-engine-20261223.zh.md,
docs/plans/replay-reservation-by-size-20261224.zh.md).

A replay takes one reservation and runs its identity probe and its stages, one after another, inside it: a line
history's segment the limit its stages get (replay.history), any other sealed replay what one of its size is measured
to take (replay.entry.reserved), an analysis the whole stage limit.

A place is one lock directory (`folder`): the MCP service's, or a ledger service's for a checkout. An flock holds
between the processes of one kernel only, and the service's replays start in the Docker VM while a checkout's start on
the host, so places cannot share a directory. The engine is what all of them see: a replay's containers say whose room
they run in and how many bytes it is (runtime.container.Held), and a look (`engine_memory`) counts the rooms of other
places. What a container holds over its room counts too, wherever it runs. A SIGKILL ends a reservation and not its
container, so this place's rooms count as its files or as its containers say, whichever is more (#6352): one so left is
hidden only by a reservation that runs no container then.

Paper and Live never stall behind research: their replays (replay.unrecorded.replay_unrecorded) and Live's comparison
children take no reservation and wait for none, but say a room no place has, so every place counts them. A held
replay's container (replay.held), which lives for days, counts at what it holds and what a day's cut may add.

Not seen from elsewhere: a replay with no container running (exporting, or between two stages), and the order of
waiting replays, which is each place's own.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
from urllib.parse import urlsplit

from ledger import db
from runtime import container
from shared import locks

# Docker's own memory beside its containers' (the engine, the VM kernel on Docker Desktop), kept free of replays.
MARGIN = 2**30
POLL = 10.0  # seconds between looks at the host's reservations while a replay waits for room in them


# A replay is reserved HEADROOM times its stages' measured peak (runtime.container.stage_peak).
HEADROOM = 2


def reservation(contracts: int, fills: int, periods: int = 0, ticks: int = 0) -> int:
    """What a replay with `contracts` contracts, `fills` fills and `ticks` quotes and trade ticks in its busiest day
    reserves, and a history segment's stages are limited to: HEADROOM times the measured bound, at most
    runtime.container.STAGE_MEMORY_BYTES. `periods`: the kline periods over a minute its source declares, where the caller knows them; elsewhere HEADROOM holds up to three of
    them, and a stage killed below the stage limit is replayed again at it."""
    return min(container.STAGE_MEMORY_BYTES, HEADROOM * container.stage_peak(contracts, fills, periods, ticks))


def folder(ledger: db.LedgerProfile) -> Path:
    """The directory of the replays' locks (shared.locks): TRADE_LOCKS when set (compose's mcp, whose ledger service
    directory is mounted read-only and whose every replay runs in its one container), else the ledger service's own."""
    return locks.directory(ledger.service_root / "locks")


def label(ledger: db.LedgerProfile) -> str:
    """The label of this place's reserved replays' containers (runtime.container.ROOM): its lock directory on this
    host (a container's own name inside one), so no two places share one."""
    place = f"{socket.gethostname()}\0{os.path.realpath(folder(ledger))}"
    return hashlib.sha256(place.encode()).hexdigest()[:16]


READ = 20.0  # seconds one request to the engine may take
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
    connection: http.client.HTTPConnection
    if url.scheme == "unix":
        connection = _Unix(url.path)
    elif url.scheme == "tcp" and url.hostname:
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


def _limit(stats) -> int:
    """A container's memory limit by its one-shot stats; what it holds when it shows none."""
    return int(((stats or {}).get("memory_stats") or {}).get("limit", 0)) or _holds(stats)


def _said(labels: dict, label: str) -> int | None:
    """The bytes a container's `label` says; None without it or with one unreadable."""
    text = labels.get(label)
    return int(text) if isinstance(text, str) and text.isascii() and text.isdigit() and int(text) else None


def engine_memory(mine: str) -> tuple[int, int, int, int]:
    """The bytes the Docker engine has (MemTotal: the VM's on Docker Desktop, the host's on Linux), what its running
    containers hold beside the replays' rooms, the rooms of the replays that run elsewhere on it (a ROOM label
    other than `mine`), and those of this place's running containers; all 0 when Docker does not answer. A room is what
    its container's RESERVED label says, else its limit. One elsewhere counts at that or at what the container holds
    once that is more; what one of this place's holds over its room counts beside the rooms. Read from the engine's API in
    one-shot form, each container's at once (#6189): `docker stats` waits two seconds for a CPU sample nobody reads
    and asks for /events, which docker-api refuses."""
    try:
        host = os.environ.get("DOCKER_HOST") or subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, text=True,
            check=True, timeout=READ).stdout.strip()
        total = int(_get(host, "/info")["MemTotal"])
        running = _get(host, "/containers/json")
        with ThreadPoolExecutor(max_workers=READERS) as readers:
            read = list(readers.map(
                lambda row: _get(host, f"/containers/{row['Id']}/stats?stream=false&one-shot=true"), running))
        other, elsewhere, here = 0, 0, 0
        for row, stats in zip(running, read, strict=True):
            labels, holds, limit = row.get("Labels") or {}, _holds(stats), _limit(stats)
            place, size = labels.get(container.ROOM), _said(labels, container.RESERVED) or limit
            grows = _said(labels, container.GROWS)
            if place is None:
                other += holds if grows is None else max(holds + grows, limit // 2)
            elif place == mine:
                here += size
                other += max(0, holds - size)
            else:
                elsewhere += max(size, holds)
        return total, other, elsewhere, here
    except (OSError, subprocess.SubprocessError, http.client.HTTPException, ValueError, LookupError, TypeError,
            AttributeError):
        return 0, 0, 0, 0


class Reservations(locks.Room):
    """The room of this place's replays (`folder`), each holding its reservation while it runs. `memory` is asked for
    what the engine has at every look, given this place's `label`, and never kept: a kept reading goes stale while
    replays run back to back, and a failed one would make every later replay wait (#6186)."""

    def __init__(self, ledger: db.LedgerProfile, memory: Callable[[str], tuple[int, int, int, int]]):
        super().__init__(folder(ledger), "segments", "segment-", "wait-")
        self.label, self.memory = label(ledger), memory

    def fits(self, need: int) -> Callable[[int], int | None]:
        """What `take` grants a replay of `need` bytes: them, while they, those held here (or shown by this place's
        containers, if more) and the limits of replays' containers running elsewhere on the engine fit in its memory
        less what its other containers hold now and MARGIN, or while none is held or seen. A read Docker did not answer
        (all 0) leaves no room beside those held here."""
        def grant(held: int) -> int | None:
            total, other, elsewhere, here = self.memory(self.label)
            held = max(held, here) + elsewhere
            return None if held and held + need > total - other - MARGIN else need
        return grant

    def says(self, need: int) -> str:
        """What keeps a replay of `need` bytes waiting, for its progress line."""
        total, other, elsewhere, here = self.memory(self.label)
        with self._step():
            waiting = len(self._live(self.waits))
        holders = {label + (f" x{len(sizes)}" if len(sizes) > 1 else ""): sum(sizes)
                   for label, sizes in self.holders().items()}
        holders["replays whose process ended"] = here - sum(holders.values())
        holders |= {"replays started elsewhere on this Docker engine": elsewhere, "other containers": other}
        held = ", ".join(f"{label} {size / 2**30:.1f} GiB" for label, size in holders.items() if size > 0)
        engine = f"{total / 2**30:.1f} GiB on the Docker engine" if total else "Docker does not answer now"
        return (f"in the host's replay reservations ({need / 2**30:g} GiB needed; {engine}; held now: {held or 'nothing'}; "
                f"waiting, with this one: {waiting}). It starts by itself, in arrival order, as those replays end; no "
                "restart is needed")
