"""The isolated container of every replay stage and of the identity probe (`runtime.container_command`),
and the Paper and Live runs' containers (`runtime.paper_command`, `runtime.live_command`).

Digest-pinned, never pulled, no network, read-only root, every capability dropped, no privilege
escalation, a process limit, the current user and a private /tmp. Only declared inputs are mounted,
read-only; a replay stage's single writable mount is its own output directory at /reports. A replay stage
also has a memory limit (STAGE_MEMORY) and is kept after it exits, so replay.seams can read whether the kernel
killed it at that limit before removing it. A Paper or Live container differs in its network (a named Docker
network, never the host's), its own memory limit, labels, and running detached.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import posixpath
import re
import tempfile
from typing import NamedTuple

from runtime.identity import LAYOUT, validate_identity
from shared import paths


def _invalid(why: str) -> ValueError:
    """A container argument the product itself got wrong. Every mount, module, name, network and limit here
    is a product constant or derived from one, so this is a program error, not a refusal an agent repairs."""
    return ValueError(f"container arguments: {why}")


PIDS_LIMIT = 256  # example value, not calibrated
CLIENT_FAILED = 125  # `docker run`'s own exit code when Docker, not the container, failed it
# Each replay stage's memory limit, swap included (user decision 2026-11-11): a stage over it is killed and its run
# refused STAGE_MEMORY_LIMIT instead of exhausting the Docker VM (docs/plans/line-close-history-test-20261110.zh.md, 7).
# A history test gives each segment's stages a lower one (replay.room.reservation).
STAGE_MEMORY_BYTES = 16 * 2**30
STAGE_MEMORY = f"{STAGE_MEMORY_BYTES // 2**30}g"
# A replay's peak (stage_peak): the most any of its stages holds that a limit cannot reclaim (memory.stat anon + kernel;
# page cache is reclaimed at a limit, not killed), as measured in docs/plans/history-width-20261205.zh.md (2026-12-23
# and 2026-12-24). BASE_BYTES holds the window of market data the native stage reads at a time, whatever the replay's
# length; each contract adds CONTRACT_BYTES, and PERIOD_BYTES for each kline period over a minute its source declares.
# FILL_BYTES is the most a fill was measured to take, at 202k fills: with fewer a replay is reserved more than it holds.
# Metrics (about 50 MiB for 600 contracts over a year) and the index series (about 0.6 GiB each for 599 contracts over a
# month; a year with both, metrics and every kline flow held 5.85 GiB, docs/plans/premium-index-20261224.zh.md) are left
# to the margin (replay.room.HEADROOM); an identity probe has a smaller one and counts their rows (ROW_BYTES).
BASE_BYTES = 1_050 * 2**20
CONTRACT_BYTES = 5_972 * 2**10
PERIOD_BYTES = 2_458 * 2**10
FILL_BYTES = 40 * 2**10
# Quotes and trade ticks: the native stage holds a UTC day of them whole, every contract's together
# (engine.run.market_events), so each one of the busiest day's past the WINDOW_TICKS that BASE_BYTES includes adds
# TICK_BYTES (docs/plans/replay-reservation-by-size-20261224.zh.md).
WINDOW_TICKS = 2_000_000
TICK_BYTES = 256
# Metrics and the index series' closes come beside a window of market data (engine.run.market_events), one a contract, five
# minutes and table. A window is a day or more, until its minute bars and marks are about the WINDOW_TICKS events of
# BASE_BYTES. Those past WINDOW_ROWS, one table's over a full window, add ROW_BYTES each to an identity probe: measured at
# 1.4 to 2.3 KiB, up to 2,104 MiB in all (docs/plans/replay-reservation-by-size-20261224.zh.md, "2026-12-31").
SIGNAL_TABLES = ("metrics", "premium_index", "index_price")
DAY_EVENTS, DAY_ROWS = 2 * 1440, 288  # of one contract
WINDOW_ROWS = WINDOW_TICKS // DAY_EVENTS * DAY_ROWS
ROW_BYTES = 2_560
UNSIZED_TICKS = STAGE_MEMORY_BYTES  # a busiest day nothing sizes: its peak is past the stage limit, which it then gets
# The limit of a runtime probe that reads no market (such a probe peaks at 11 to 58 MiB, #6203): the image's declared
# layout, its engine sources, a source's declared warm-up, an identity probe without an export. One that reads an export
# gets probe_memory, and runs inside the room held for its replay or registration (#6254).
PROBE_MEMORY_BYTES = 256 * 2**20
# A Live daily comparison's child container (live/daily.py) replays each trading start from its warm-up (#5082), so it
# peaks with the run's age, about COMPARE_DAY_MIB a day over COMPARE_BASE_MIB
# (docs/plans/derived-host-limits-20261208.zh.md). Its limit is that times COMPARE_SAFETY, in COMPARE_STEP_MIB steps;
# Paper's admission reserves the same (paper/memory.live_reserve).
COMPARE_BASE_MIB = 880
COMPARE_DAY_MIB = 9
COMPARE_SAFETY = 1.5
COMPARE_STEP_MIB = 64
COMPARE_CARRY_DAYS = 8  # an earlier trading start is still replayed up to this long after its process ended
MEMINFO = Path("/proc/meminfo")
# The sizes `docker stats` prints.
UNITS = {"B": 1, "KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "TiB": 2**40, "kB": 10**3, "MB": 10**6, "GB": 10**9,
         "TB": 10**12}
SIZE = re.compile(r"\s*([0-9.]+)\s*([A-Za-z]+)\s*\Z")
# Each stage's CPU limit: none, unless a process lowers it (Paper's in-run comparison, beside the runners).
STAGE_CPUS: str | None = None
NETWORK = re.compile(r"[a-z0-9][a-z0-9_.-]{0,62}\Z")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")  # a name Docker accepts, which no option can be read from
REPORTS = "/reports"
# A replay's market export copied into a named volume on Docker Desktop (runtime.inputs, #5907): stages mount it
# read-only; a fill container, created and never started, holds it writable at /reports for `docker cp`, and a keeper,
# created once the copy is whole and never started either, holds it for as long as it is kept; both carry KEPT, the
# export root copied. The name carries a hash of the creating process's temporary root: docker-api admits only a
# volume of one of its own roots, so Paper's instance never fills, mounts or removes the MCP service's.
INPUTS_VOLUME = re.compile(r"trade-inputs-[0-9a-f]{8}-[0-9a-f]{32}\Z")
FILL_SUFFIX = "-fill"
KEPT = "trade.inputs"
DESKTOP_SHARE = "fakeowner"  # a Docker Desktop bind mount's type in /proc/self/mountinfo (shared/locks.py)
FILL_MEMORY = "64m"  # a fill container or a keeper never runs; docker-api refuses a container without a memory limit


@dataclass(frozen=True)
class Volume:
    """A stage mount's source that is an inputs volume (INPUTS_VOLUME), not a host path."""
    name: str


def inputs_volume_name(content: str) -> str:
    """The inputs volume of `content` (an export root and what its files are): this process's temporary root, then
    the content's hash, so every process of that root names the same volume for the same export."""
    owner = hashlib.sha256(os.path.realpath(tempfile.gettempdir()).encode()).hexdigest()[:8]
    return f"trade-inputs-{owner}-{hashlib.sha256(content.encode()).hexdigest()[:32]}"


def keeper(volume: Volume) -> str:
    """The name of the container that keeps `volume`: a name both docker-api instances let their caller use."""
    return "runtime-" + volume.name.removeprefix("trade-")
# SIGTERM to SIGKILL when Docker stops a paper container, `paper stop` or a Docker or host restart: Docker's
# default 10 s cut the runner off while it cancelled its orders and wrote its summary (paper run 4, 2026-10-31).
PAPER_STOP_SECONDS = 30
LIVE_STOP_SECONDS = 120  # a Live runner is never force-stopped early (live.host)
# The docker client's own variables; nothing else of the host's environment reaches a Paper or Live docker call.
DOCKER_ENV = ("PATH", "HOME", "TMPDIR", "USER", "LANG", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT",
              "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY")


def docker_env() -> dict[str, str]:
    """The environment of a docker client call: DOCKER_ENV's variables of this process, nothing else."""
    return {name: os.environ[name] for name in DOCKER_ENV if name in os.environ}
# Characters that end a field or record of Docker's CSV --mount value, so a source or target holding one would carry
# options of its own (such as dropping ",readonly").
MOUNT_SEPARATORS = paths.MOUNT_SEPARATORS
# A stage mount may not cover the root, the container's scratch space or the image's own code.
PROTECTED_TARGETS = ("/tmp", "/opt/trade")


def _covers(target: str, protected: str) -> bool:
    """`target` is `protected`, lies under it, or lies over it (an ancestor directory)."""
    return (target == protected or target.startswith(protected + "/")
            or protected.startswith(target.rstrip("/") + "/"))


REPLAY_MODULES = {LAYOUT[key] for key in ("runner_module", "audit_module", "fingerprint_module")}


def _normal(target: object) -> str | None:
    """The absolute path Docker mounts at `target`; None for a target that is not a string."""
    # normpath keeps a leading "//" (POSIX leaves it implementation-defined); Docker reads it as "/".
    return "/" + posixpath.normpath(target).lstrip("/") if isinstance(target, str) else None


def _check_mounts(mounts: Sequence[tuple[Path | Volume, str, bool]],
                  require_reports: bool) -> list[tuple[Path | Volume, str, bool]]:
    targets, writable, normalized = [], [], []
    for host, target, readonly in mounts:
        if isinstance(host, Volume):
            if not INPUTS_VOLUME.fullmatch(host.name) or not readonly:
                raise _invalid(f"volume {host.name!r} is not a read-only inputs volume")
        elif not Path(host).is_absolute() or not Path(host).exists():
            raise _invalid(f"mount source {host} is not an existing absolute path")
        normal = _normal(target)
        source = host if isinstance(host, Volume) else Path(host).resolve()  # --mount names the resolved source
        if (normal is None or not target.startswith("/") or normal in targets or normal == "/"
                or any(mark in normal + (source.name if isinstance(source, Volume) else str(source)) for mark in MOUNT_SEPARATORS)
                or any(_covers(normal, protected) for protected in PROTECTED_TARGETS)):
            raise _invalid(f"mount target {target!r} is not absolute, repeats, is the root, or lies over or "
                           "under /tmp or the image's code")
        targets.append(normal)
        if not readonly:
            writable.append(normal)
        normalized.append((source, normal, readonly))
    if any(target != REPORTS for target in writable) or len(writable) > 1:
        raise _invalid(f"writable mounts {writable}: only /reports may be writable")
    if require_reports and not writable:
        raise _invalid("the stage has no writable /reports mount")
    return normalized


def _run(identity: dict, mounts: Sequence[tuple[Path | Volume, str, bool]], module: str, argv: list[str],
         modules: set[str], require_reports: bool, run_options: list[str], start: tuple[str, ...] = ("-m",)) -> list[str]:
    if module not in modules:
        raise _invalid(f"{module!r} is not a module the {identity['runtime_contract']} layout declares")
    head = _docker_run(identity, mounts, require_reports, run_options)
    if any(not isinstance(value, str) for value in argv):
        raise _invalid("every container argument must be a string")
    return [*head, *start, module, *argv]


# A named container's label: the temporary directory of the process that ran it, so the service whose temporary root
# holds it removes what an earlier run of its own left (mcp_service/sweep.py containers), never another's.
OWNER = "trade.temporary"


# What a container says of the engine's memory, for every place's look at it (replay.room.engine_memory,
# docs/plans/replay-room-one-engine-20261223.zh.md): whose room it runs in, and how many bytes that is when not its limit.
ROOM = "trade.replay.room"
RESERVED = "trade.replay.reserved"
# The room of the replays that are no trial (replay.unrecorded.replay_unrecorded: Paper's and Live's, which wait for no
# research replay): no place's own (replay.room.label is a digest), so every place counts them.
UNRECORDED = "0" * 16
# A held replay's container (replay.held) lives for days and runs in no room: it says what a day's cut may add at once,
# CUT_BYTES a contract, and counts at what it holds plus that, never under half its limit.
GROWS = "trade.replay.grows"
CUT_BYTES = 4 * 2**20


class Held(NamedTuple):
    """The room a replay's containers run in: the place that holds it (replay.room.label, or UNRECORDED) and its bytes."""
    room: str
    size: int


def _named(name: object, held: Held | None = None, limit: int | None = None) -> list[str]:
    """`--name name`, for a name Docker accepts (a program error for any other, one starting with "-" among them),
    the OWNER label and, in a room, the ROOM label, with the RESERVED one unless the room is the container's own
    `limit` in bytes."""
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise _invalid(f"container name {name!r} is not a Docker container name")
    labels = {OWNER: os.path.realpath(tempfile.gettempdir())}
    if held is not None:
        room, size = held
        if not re.fullmatch(r"[0-9a-f]{16}", room):
            raise _invalid(f"room {room!r} is not a replay room's label")
        if type(size) is not int or size <= 0:
            raise _invalid(f"reserved {size!r} is not a byte count")
        labels[ROOM] = room
        if limit is None or size < limit:
            labels[RESERVED] = str(size)
    return ["--name", name, *(part for key, value in labels.items() for part in ("--label", f"{key}={value}"))]


def _docker_run(identity: dict, mounts: Sequence[tuple[Path | Volume, str, bool]], require_reports: bool,
                run_options: list[str]) -> list[str]:
    """The isolated `docker run` up to the image reference, its python entrypoint's arguments left to the caller."""
    checked = _check_mounts(list(mounts), require_reports)
    result = ["docker", "run", *run_options, "--pull", "never",
              "--platform", identity["platform"], "--read-only", "--cap-drop", "ALL",
              "--security-opt", "no-new-privileges", "--pids-limit", str(PIDS_LIMIT),
              "--user", f"{os.geteuid()}:{os.getegid()}", "--tmpfs", "/tmp:rw,nosuid,noexec,size=1073741824",
              "--env", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "python"]
    # Volumes after every bind: on Docker Desktop a bind created after a volume, from inside the VM (the MCP service
    # through docker-api), is inspected at its /host_mnt path, which docker-api's start check cannot resolve (#5907).
    for host, target, readonly in sorted(checked, key=lambda mount: isinstance(mount[0], Volume)):
        value = (f"type=volume,source={host.name}" if isinstance(host, Volume) else f"type=bind,source={host}")
        result += ["--mount", f"{value},target={target}" + (",readonly" if readonly else "")]
    return [*result, identity["image_ref"]]


def fill_commands(identity: dict, volume: Volume, source: Path, name: str) -> list[list[str]]:
    """The docker calls that copy the directory `source` into the inputs volume `volume`: create the fill container
    `name` (ending FILL_SUFFIX), isolated as a stage, never started, with `volume` its one mount, writable at /reports;
    `docker cp` into it; create the volume's keeper, which mounts it read-only and names `source`; remove the fill
    container. So a volume is whole exactly when its keeper exists, and some container mounts it from its first byte
    until it is removed."""
    identity = validate_identity(identity)
    if not INPUTS_VOLUME.fullmatch(volume.name) or not name.endswith(FILL_SUFFIX):
        raise _invalid(f"fill of {volume.name!r} by {name!r}: not an inputs volume or a fill container")
    if not Path(source).is_absolute() or not Path(source).is_dir():
        raise _invalid(f"fill source {source} is not an existing absolute directory")

    def create(named: str, mount: str) -> list[str]:
        return ["docker", "create", *_named(named), "--label", f"{KEPT}={source}", "--network", "none",
                "--memory", FILL_MEMORY, "--memory-swap", FILL_MEMORY, "--pull", "never",
                "--platform", identity["platform"], "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--pids-limit", str(PIDS_LIMIT),
                "--user", f"{os.geteuid()}:{os.getegid()}", "--entrypoint", "python",
                "--mount", f"type=volume,source={volume.name},target={REPORTS}{mount}", identity["image_ref"], "-c", ""]
    return [create(name, ""), ["docker", "cp", "--quiet", f"{Path(source).resolve()}/.", f"{name}:{REPORTS}"],
            create(keeper(volume), ",readonly"), ["docker", "rm", "--force", name]]


def _probe(name: str, memory: int | None = None, held: Held | None = None) -> list[str]:
    """A probe container's run options: named, removed on exit, no network, limited to `memory` bytes (default
    PROBE_MEMORY_BYTES) with no swap; it always says how many bytes the room it runs in is, since its own limit is another."""
    size = memory_size(PROBE_MEMORY_BYTES if memory is None else memory)
    return [*_named(name, held), "--rm", "--network", "none", "--memory", size, "--memory-swap", size]


def probe_memory(contracts: int, ticks: int = 0, days: int = 0, tables: int = 0) -> int:
    """The memory limit in bytes of an identity probe that reads an export of `contracts` contracts over `days` days with
    `tables` of SIGNAL_TABLES and `ticks` quotes and trade ticks in its busiest day: it opens the market as the native
    stage does and stops at its first event, so PROBE_MEMORY_BYTES over what a stage of it with no fills peaks at
    (stage_peak) and ROW_BYTES for each row past WINDOW_ROWS in its first window, at most twice that peak, with ticks
    always (it holds its first day's whole, and a killed probe is not run again), and at most the stage limit."""
    peak = stage_peak(contracts, 0, 0, ticks)
    rows = min(contracts * days, max(contracts, WINDOW_TICKS // DAY_EVENTS)) * DAY_ROWS * tables
    needed = PROBE_MEMORY_BYTES + peak + ROW_BYTES * max(0, rows - WINDOW_ROWS)
    return min(STAGE_MEMORY_BYTES, 2 * peak if ticks else needed, 2 * peak)


# Prints, as a line of JSON, the source paths the image's own engine.config declares (no --describe field says them;
# runtime.inspect_runtime checks an image against this declaration), then becomes `python -m` of its arguments.
DECLARED_THEN_RUN = ("import json, os, sys, engine.config\n"
                     "print(json.dumps(engine.config.RUNTIME_SOURCE_PATHS), flush=True)\n"
                     "os.execv(sys.executable, [sys.executable, '-m', *sys.argv[1:]])")


def command(identity: dict, mounts: list[tuple[Path | Volume, str, bool]], module: str, argv: list[str], *,
            name: str, memory: int | None = None, held: Held | None = None) -> list[str]:
    """The identity probe's docker run argument list, which prints the image's declared source paths before the
    module's own output (DECLARED_THEN_RUN): the checks of `container_command` without requiring
    /reports (the probe writes nothing), limited to `memory` bytes (default PROBE_MEMORY_BYTES, for a probe that
    mounts no export; `probe_memory` for one that does), removed on exit, in the room `held`."""
    identity = validate_identity(identity)
    return _run(identity, mounts, module, argv, REPLAY_MODULES, False, _probe(name, memory, held),
                ("-c", DECLARED_THEN_RUN))


# Prints, as JSON, the WARMUP the source at argv[1] (class argv[2], sha256 argv[3]) declares, as the image's own loader
# reads it (engine.load.load_strategy, which a replay runs): each kline period's bars and FUNDING's settlements when it
# declares any. A preliminary comparison fetches the periods' klines; Paper's recovery check exports the history before
# its start. What the source prints while it loads goes to stderr. A source the loader refuses answers {"REFUSED": the
# refusal's text, which starts with its code}; a file it cannot read, or other bytes than given, fails the probe.
DECLARED_WARMUP = ("import contextlib, json, pathlib, sys; from engine import config, load\n"
                   "try:\n"
                   "    with contextlib.redirect_stdout(sys.stderr):\n"
                   "        loaded = load.load_strategy(pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3])\n"
                   "except config.Refusal as refusal:\n"
                   "    if refusal.code in ('SOURCE_UNREADABLE', 'CONTENT_HASH_MISMATCH'):\n"
                   "        raise\n"
                   "    sys.exit(print(json.dumps({'REFUSED': str(refusal)})))\n"
                   "print(json.dumps(dict(loaded.warmup) | ({'FUNDING': loaded.funding} if loaded.funding else {})"
                   " | {'METRICS': getattr(loaded, 'metrics', '5-MINUTE')}))")
SOURCE_MOUNT = "/strategy"


def declared_warmup_command(identity: dict, source_dir: Path, entry_class: str, source_sha256: str, *,
                            name: str) -> list[str]:
    """The docker run argument list printing the WARMUP and METRICS of `source_dir`/strategy.py (DECLARED_WARMUP), isolated
    as the probe is, its directory mounted read-only, removed on exit."""
    identity = validate_identity(identity)
    if any(not isinstance(value, str) for value in (entry_class, source_sha256)):
        raise _invalid("every container argument must be a string")
    return [*_docker_run(identity, [(source_dir, SOURCE_MOUNT, True)], False,
                         _probe(name)),
            "-c", DECLARED_WARMUP, f"{SOURCE_MOUNT}/strategy.py", entry_class, source_sha256]


# Prints, as JSON, what the image's own runner says to a replay of each source of argv[2] ([[sha256, class], ...], its file
# <sha256>.py in argv[1]) with the runner arguments that follow: null, or the [code, text] engine.run.plan refuses it with
# after reading its inputs as engine.run.main does. Sources that declare the same have one plan. Only plan's
# refusals are answers: any other failure ends the probe.
PLANNED = ("import contextlib, json, pathlib, sys\n"
           "from engine import config, load, run\n"
           "given, answers, plans = config.parse_configuration(['--describe', *sys.argv[3:]]), [], {}\n"
           "window, symbols = given.window, list(given.symbols)\n"
           "rows = load.read_market(given.market_root, symbols, given.market_day, window.start_ns, window.end_ns)\n"
           "pool = config.read_universe(given.universe_path, symbols)\n"
           "for digest, entry_class in json.loads(sys.argv[2]):\n"
           "    with contextlib.redirect_stdout(sys.stderr):\n"
           "        loaded = load.load_strategy(pathlib.Path(sys.argv[1], digest + '.py'), entry_class, digest)\n"
           "    declared = loaded.warmup, loaded.funding, loaded.metrics\n"
           "    if declared not in plans:\n"
           "        try:\n"
           "            run.plan(rows, window, loaded, pool, given.execution == 'quotes', given.tracks)\n"
           "            plans[declared] = None\n"
           "        except config.Refusal as refusal:\n"
           "            plans[declared] = [refusal.code, str(refusal)]\n"
           "    answers.append(plans[declared])\n"
           "print(json.dumps(answers))")


def planned_command(identity: dict, mounts: Sequence[tuple[Path | Volume, str, bool]], source_dir: Path,
                    sources: list[tuple[str, str]], argv: list[str], *, name: str, held: Held | None = None) -> list[str]:
    """The docker run argument list printing PLANNED's answers for `sources` (sha256, class), whose files `source_dir`
    holds, over the export `mounts` give and the runner arguments `argv`: isolated as the probe is, everything read-only,
    in the room `held`, at the stage limit, since it holds what a native stage does until its first event."""
    identity = validate_identity(identity)
    return [*_docker_run(identity, [*mounts, (source_dir, SOURCE_MOUNT, True)], False,
                         _probe(name, STAGE_MEMORY_BYTES, held)),
            "-c", PLANNED, SOURCE_MOUNT, json.dumps(sources), *argv]


# Prints, as JSON, the sha256 of each engine/*.py file the image holds (an execution image copies every one of its build
# revision's; runtime.image.require_main_build compares them for Live).
EXECUTION_SOURCES = ("import hashlib, json, pathlib, engine; root = pathlib.Path(engine.__file__).parent; "
                     "print(json.dumps({'engine/' + p.name: hashlib.sha256(p.read_bytes()).hexdigest() "
                     "for p in sorted(root.glob('*.py'))}))")


def execution_sources_command(identity: dict, *, name: str) -> list[str]:
    """The docker run argument list printing the image's engine/*.py hashes (EXECUTION_SOURCES), isolated as the probe
    is, with no mount, removed on exit."""
    identity = validate_identity(identity)
    return [*_docker_run(identity, [], False, _probe(name)),
            "-c", EXECUTION_SOURCES]


def stage_peak(contracts: int, fills: int, periods: int = 0, ticks: int = 0) -> int:
    """The bytes a replay's stages hold at most over `contracts` contracts with `fills` fills, a source declaring
    `periods` kline periods over a minute and `ticks` quotes and trade ticks in the busiest day, as measured
    (BASE_BYTES ... TICK_BYTES)."""
    return BASE_BYTES + (CONTRACT_BYTES + PERIOD_BYTES * periods) * contracts + FILL_BYTES * fills \
        + TICK_BYTES * max(0, ticks - WINDOW_TICKS)


def compare_child_mib(days: int) -> int:
    """The memory limit in MiB of a Live daily comparison's child container for a run `days` days past its warm-up."""
    need = math.ceil(COMPARE_SAFETY * (COMPARE_BASE_MIB + COMPARE_DAY_MIB * max(days, 0)))
    return -(-need // COMPARE_STEP_MIB) * COMPARE_STEP_MIB


# A Paper or Live runner's limit by its contracts, which Paper reserves: BASE + PER_CONTRACT per contract, rounded up
# to STEP (user's choice, 2026-12-03; docs/plans/paper-admission-by-memory.zh.md §6). Paper pools of 209 and 518
# contracts leveled at 814 and 1 645 MiB on macOS, measured while the native cache still kept 10 000 marks and funding updates
# a contract (it keeps one since #5031), and one-minute bars add about 1 MiB a contract within a week; a 21-contract run
# peaked at 596 MiB on the release host (THP on). 576 MiB at 1 contract, 704 at 21, 2 240 at 209, 4 672 at 518. The egress
# proxy holds about 20 MiB.
RUNNER_BASE_MIB = 512
RUNNER_PER_CONTRACT_MIB = 8
RUNNER_STEP_MIB = 64
# A long WARMUP takes more than PER_CONTRACT while it is read, as rows, bars and trade flows at once: 2 525 klines a contract
# peaked at 665, 923, 1 435 and 2 437 MiB with 25, 50, 100 and 200 contracts
# (#6712). A contract then counts WARM and PER_BAR for each kline declared, where that is more than PER_CONTRACT:
# above 682 klines a contract.
RUNNER_WARM_MIB = 4
RUNNER_PER_BAR_KIB = 6


def runner_mib(contracts: int, warmup: Mapping[str, int]) -> int:
    """The memory limit in MiB of a runner of `contracts` contracts whose source declares `warmup`
    (runtime.image.declared_warmup); Live gives one no less than live.configuration.RUNNER_MIN_MIB."""
    klines = sum(count for period, count in warmup.items() if period != "FUNDING")
    each = max(RUNNER_PER_CONTRACT_MIB * 1024, RUNNER_WARM_MIB * 1024 + RUNNER_PER_BAR_KIB * klines)
    need = RUNNER_BASE_MIB * 1024 + each * contracts
    return -(-need // (RUNNER_STEP_MIB * 1024)) * RUNNER_STEP_MIB


def host_memory() -> dict[str, int] | None:
    """The host's MemTotal and MemAvailable in MiB, as the daemon's /proc shows them (a container sees its host's), or
    None where there is none (a macOS shell, whose Docker runs in a VM)."""
    try:
        found = {line.split(":")[0]: int(line.split()[1]) // 1024 for line in MEMINFO.read_text().splitlines()
                 if line.startswith(("MemTotal:", "MemAvailable:"))}
    except (OSError, ValueError, IndexError):
        return None
    return found if len(found) == 2 else None


def size_bytes(text: str) -> int:
    """A size as `docker stats` prints it (302.5MiB, 42kB), in bytes."""
    found = SIZE.match(text)
    if found is None or found.group(2) not in UNITS:
        raise ValueError(f"unreadable container memory {text!r}")
    return int(float(found.group(1)) * UNITS[found.group(2)])


def memory_size(limit: int | None) -> str:
    """Docker's --memory value of a stage limit in bytes (STAGE_MEMORY when None), in whole MiB rounded up; a limit
    that is no positive whole number is a program error (Docker reads 0 as no limit)."""
    if limit is None:
        return STAGE_MEMORY
    if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
        raise _invalid(f"memory limit {limit!r} is not a positive number of bytes")
    return f"{-(-limit // 2**20)}m"


def _limit(memory: int | None) -> int:
    """A stage limit in bytes (STAGE_MEMORY_BYTES when None)."""
    return STAGE_MEMORY_BYTES if memory is None else memory


def _cpus(cpus: str | None) -> list[str]:
    """`--cpus` of a CPU limit, none when not given."""
    if cpus is None:
        return []
    if not re.fullmatch(r"(0\.(0[1-9]|[1-9][0-9]?)|[1-9][0-9]?(\.[0-9]{1,2})?)", cpus):
        raise _invalid(f"cpu limit {cpus!r} is not a number of CPUs above 0, such as 0.5")
    return ["--cpus", cpus]


def container_command(identity: dict, mounts: list[tuple[Path, str, bool]], module: str, argv: list[str],
                      name: str, memory: int | None = None, held: Held | None = None) -> list[str]:
    """One replay stage's command: a module the contract's layout declares, existing absolute host
    paths, distinct normalized absolute targets clear of /, /tmp and the image's code, and exactly one
    writable mount, /reports. `name` names the container so an interrupt can stop it and its exit state can be
    read; it has `memory` bytes (default STAGE_MEMORY) and no swap, and is not removed on exit (replay.seams
    removes it), STAGE_CPUS when set, and runs in the room `held` when its replay has one."""
    identity = validate_identity(identity)
    size = memory_size(memory)
    return _run(identity, mounts, module, argv, REPLAY_MODULES, True,
                [*_named(name, held, _limit(memory)), "--network", "none", "--memory", size, "--memory-swap", size,
                 *_cpus(STAGE_CPUS)])


CODE_ROOT = PROTECTED_TARGETS[1]  # where the runtime image holds its code (engine/runtime/replay.Dockerfile WORKDIR)
ANALYSIS_LIB = "/work/lib"  # the product's own packages the runtime image lacks (market, shared), copied in read-only


def analysis_command(identity: dict, mounts: list[tuple[Path, str, bool]], argv: list[str], name: str,
                     memory: int | None = None, held: Held | None = None) -> list[str]:
    """An analysis container's command (runtime.analysis): the script /work/script.py of the read-only /work mount,
    run by the image's python with `argv`, importing the image's engine and the copied ANALYSIS_LIB; the stage checks
    and limits of `container_command` and exactly one writable mount, /reports; kept after it exits, as a stage is, so
    its runner (replay.seams) reads a memory kill and removes it; in the room `held` when it has one."""
    identity = validate_identity(identity)
    size = memory_size(memory)
    if any(not isinstance(value, str) for value in argv):
        raise _invalid("every container argument must be a string")
    head = _docker_run(identity, mounts, True, [*_named(name, held, _limit(memory)), "--network", "none",
                                                "--memory", size, "--memory-swap", size,
                                                "--env", f"PYTHONPATH={ANALYSIS_LIB}:{CODE_ROOT}", *_cpus(STAGE_CPUS)])
    return [*head, "/work/script.py", *argv]


def _detached(identity: dict, mounts: list[tuple[Path, str, bool]], module: str, argv: list[str],
              modules: tuple[str, ...], *, name: str, network: str, memory: str, labels: dict[str, str],
              stop_seconds: int, cpus: str | None = None) -> list[str]:
    """A detached Paper or Live container: one of `modules`, keys of `LAYOUT`, on one named
    Docker network (never `host`, `bridge` or `none`: the caller creates it), with a memory limit (and a CPU limit
    when given), `stop_seconds` to stop, string labels, and the stage checks of `container_command`. It is kept
    after it exits, so its exit code and log stay readable until the caller removes it."""
    if not NETWORK.fullmatch(network) or network in ("host", "bridge", "none", "default"):
        raise _invalid(f"network {network!r} is not a named Docker network")
    if not re.fullmatch(r"[1-9][0-9]{0,5}[mg]", memory):
        raise _invalid(f"memory limit {memory!r} is not a size such as 4g")
    if not NETWORK.fullmatch(name) or any(not isinstance(key, str) or not isinstance(value, str) or "=" in key
                                          or "\n" in key + value for key, value in labels.items()):
        raise _invalid("the container name or labels are malformed")
    options = ["--detach", "--name", name, "--network", network, "--memory", memory, "--memory-swap", memory,
               "--log-driver", "json-file", "--log-opt", "max-size=10m", "--log-opt", "max-file=3",
               "--stop-timeout", str(stop_seconds)]
    options += _cpus(cpus)
    for key, value in sorted(labels.items()):
        options += ["--label", f"{key}={value}"]
    return _run(identity, mounts, module, argv, {LAYOUT[key] for key in modules}, True, options)


def paper_command(identity: dict, mounts: list[tuple[Path, str, bool]], module: str, argv: list[str], *,
                  name: str, network: str, memory: str, labels: dict[str, str],
                  cpus: str | None = None) -> list[str]:
    """A paper container's command: the contract layout's paper runner or egress proxy (`_detached`), with
    PAPER_STOP_SECONDS to stop."""
    identity = validate_identity(identity)
    return _detached(identity, mounts, module, argv, ("paper_module", "egress_module"), name=name, network=network,
                     memory=memory, labels=labels, stop_seconds=PAPER_STOP_SECONDS, cpus=cpus)


SECRET = "/run/secrets/binance.json"  # where a Live runner reads its trading credential


def live_command(identity: dict, mounts: list[tuple[Path, str, bool]], module: str, argv: list[str], *,
                 name: str, network: str, memory: str, labels: dict[str, str]) -> list[str]:
    """A separate private Live runner or egress container (`_detached`), with LIVE_STOP_SECONDS to stop.

    A trading credential is a read-only file mounted at one fixed path. No host environment
    values are forwarded. A runner is never force-stopped; containers stay until the run has ended.
    """
    identity = validate_identity(identity)
    secrets = [(path, target, readonly) for path, target, readonly in mounts if _normal(target) == SECRET]
    if module == "engine.live" and (len(secrets) != 1 or not secrets[0][2] or not secrets[0][0].is_file()):
        raise _invalid("Live requires one read-only Binance credential file mount")
    if module == "engine.egress" and any(_covers(_normal(target) or "", SECRET) for _, target, _ in mounts):
        raise _invalid("the Live egress proxy cannot mount exchange credentials")
    return _detached(identity, mounts, module, argv, ("live_module", "egress_module"), name=name, network=network,
                     memory=memory, labels=labels, stop_seconds=LIVE_STOP_SECONDS)
