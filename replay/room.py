"""Room for replays in the Docker engine's memory (`replay.room`): the memory limits of the replays every process on
this engine runs (#5662, #5920). A replay's identity probe and stages run one after another, so a replay holds one
reservation while they run (#6254): line history's segments (replay.history), of the limit their stages get, and every other sealed replay
(replay.entry.admitted: explorations, prechecks, research runs and reproductions, of what a replay of their size is
measured to take, replay.entry.reserved; analyses, of the whole stage limit) take theirs from the same files, so several research sessions and line histories in one place never hold more than the engine's memory.

A place is one lock directory (`folder`): the MCP service's, or a ledger service's for a checkout. An flock holds
between the processes of one kernel only, and the service's replays start in the Docker VM while a checkout's start on
the host, so places cannot share a directory. The engine is what all of them see: a reserved replay's containers carry
their place's `label`, and a look counts the limits of running containers labelled elsewhere as held there (#6188,
docs/plans/replay-room-one-engine-20261223.zh.md). A replay that reserved less than its containers' limit
(replay.entry.reserved) says so on them (runtime.container.RESERVED): elsewhere it counts at that, and wherever it is
looked at, here too, at what it holds once that is more (#6179). A probe says the reservation it runs in the same way, whatever its own limit (#6265). The replays that are no trial (replay.entry.replay_unrecorded: Paper's and
Live's comparisons, Paper's recovery check) hold no reservation and wait for none, so Paper and Live never stall behind research; their containers
say a room no place has (runtime.container.UNRECORDED) and so count at their limits everywhere (#6271), as do Live's
comparison child containers; a held replay's container (replay.held), which lives for days, counts at what it holds and
what a day's cut may add (runtime.container.GROWS), never under half its limit (#6285). A replay elsewhere that has no
labelled container running (exporting, or between two stages) is not seen for that long, and the order of waiting replays is each place's own.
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


def _reserved(labels: dict, label: str = container.RESERVED) -> int | None:
    """The bytes a container's RESERVED label says its replay reserved (or its GROWS `label`, what it may add at
    once); None without one or with one unreadable (it then counts at its limit, or as adding nothing)."""
    text = labels.get(label)
    return int(text) if isinstance(text, str) and text.isascii() and text.isdigit() and int(text) else None


def engine_memory(mine: str) -> tuple[int, int, int]:
    """The bytes the Docker engine has (MemTotal: the VM's on Docker Desktop, the host's on Linux), what its running
    containers that are no reserved replay's hold now (a held replay's, with what it may add at once and never under
    half its limit), and what those of replays reserved elsewhere (a ROOM label other than `mine`) are counted at:
    their limits, or with a RESERVED label what it says or what they hold, the more of the two; (0, 0, 0) when Docker does not answer. Containers labelled `mine` are left out, this place's
    reservations count them, but for what one with a RESERVED label holds over it, which counts with the containers
    that are no replay's. Read from the engine's API in one-shot form, each container's at once (#6189): `docker
    stats` waits two seconds for a CPU sample nobody reads and asks for /events, which docker-api refuses."""
    try:
        host = os.environ.get("DOCKER_HOST") or subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture_output=True, text=True,
            check=True, timeout=READ).stdout.strip()
        total = int(_get(host, "/info")["MemTotal"])
        labels = {row["Id"]: row.get("Labels") or {} for row in _get(host, "/containers/json")}
        rooms = {found: given.get(container.ROOM) for found, given in labels.items()}
        reserved = {found: _reserved(given) for found, given in labels.items()}
        looked = [found for found, room in rooms.items() if room != mine or reserved[found] is not None]
        with ThreadPoolExecutor(max_workers=READERS) as readers:
            read = dict(zip(looked, readers.map(
                lambda found: _get(host, f"/containers/{found}/stats?stream=false&one-shot=true"), looked), strict=True))
        other, elsewhere = 0, 0
        for found, stats in read.items():
            if rooms[found] is None:  # a held replay's container says what a day's cut may add (container.GROWS)
                grows = _reserved(labels[found], container.GROWS)
                other += _holds(stats) if grows is None else max(_holds(stats) + grows, _limit(stats) // 2)
            elif rooms[found] == mine:
                other += max(0, _holds(stats) - (reserved[found] or 0))
            elif reserved[found] is None:
                elsewhere += _limit(stats)
            else:
                elsewhere += max(reserved[found] or 0, _holds(stats))
        return total, other, elsewhere
    except (OSError, subprocess.SubprocessError, http.client.HTTPException, ValueError, LookupError, TypeError,
            AttributeError):
        return 0, 0, 0


class Reservations(locks.Room):
    """The room of this place's replays (`folder`), each holding its reservation while it runs. `memory` is asked for
    what the engine has at every look, given this place's `label`, and never kept: a kept reading goes stale while
    replays run back to back, and a failed one would make every later replay wait (#6186)."""

    def __init__(self, ledger: db.LedgerProfile, memory: Callable[[str], tuple[int, int, int]]):
        super().__init__(folder(ledger), "segments", "segment-", "wait-")
        self.label, self.memory = label(ledger), memory

    def fits(self, need: int) -> Callable[[int], int | None]:
        """What `take` grants a replay of `need` bytes: them, while they, those held here and the limits of replays'
        containers running elsewhere on the engine fit in its memory less what its other containers hold now and
        MARGIN, or while none is held here or seen elsewhere. A read Docker did not answer (0, 0, 0) leaves no room
        beside those held here."""
        def grant(held: int) -> int | None:
            total, other, elsewhere = self.memory(self.label)
            held += elsewhere
            return None if held and held + need > total - other - MARGIN else need
        return grant
