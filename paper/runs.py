"""Paper runs on the host (`paper.start`, `paper.stop`, `paper.seal`, `paper.delete`, `paper.listing`).

Each run is two containers of the same digest-pinned runtime image on a Docker network of its own that
has no route out (`--internal`):

- the runner, ``python -m engine.paper``: the candidate's source, live Binance public data, Sandbox fills;
- the egress proxy, ``python -m engine.egress``: the one container also on the outbound bridge network,
  tunnelling to Binance's public USD-M hosts only.

Docker is called with an allowlisted environment and passes no variable into a container beyond the
image's own, so no credential of the host's shell can reach a run (docs/plans/paper-trading-design.zh.md
§3). The candidate's source is copied from the research ledger into the Paper database (a profile that
holds "paper", ledger/paper.py); the run is declared there before its containers start and sealed after they
end. Its working directory lives beside the Paper database's service
(``<service>/paper/<database>/<paper_id>``) until it is sealed: the sealed files hold what a sealed run is
read from. Sealing a sealed run again removes whatever of its containers, network or directory is still there.
One run per source at a time. A run is admitted by memory, not by count (docs/plans/paper-admission-by-memory.zh.md,
docs/plans/derived-host-limits-20261208.zh.md): its containers' limits, sized by its contracts, are its reservation.
The host derives the room for it: its available memory, less what a release handoff takes (RELEASE_MEMORY_MIB,
deploy/release_host.py), what a Live daily comparison takes while a Live run runs and how much the Paper and Live
containers already running may still grow (each one's limit less its use now). TRADE_PAPER_MEMORY, when set, also caps
this ledger's reservations.
"""

from __future__ import annotations

from collections.abc import Callable, Collection
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from deploy.release_host import RELEASE_MEMORY_MIB
from engine.config import ACCOUNT_CONTRACT, Refusal as RuntimeRefusal, leverage_of
from ledger import db, paper as records, strategies
from crosscheck import run_journal
from shared.files import atomic_write
from shared.refusals import Refusal, refuse
from runtime import container, image
from engine import paper_checkpoint as checkpoint, signals
from market.universe import outside, selection
from runtime.container import host_memory as _meminfo
from paper.memory import (BUDGET_DEFAULT, EGRESS_MEMORY, budget, live_reserve, mib, runner_memory,
                          shortfall)
from paper.recovery import bind, bound_terms, identity as recovery_identity, launched, operation, require_held, serialized


# A runner's CPU limit, not a reservation: CPU is not admitted. A pool's warm-up must finish within 45 s of T; with 0.5
# CPU the release host (Skylake vCPUs, single-threaded Python about 7 times slower than the Mac) finished none of 209
# contracts (#4143), so a runner gets at least RUNNER_CPUS (every core of a smaller host). Where the host can be read,
# its share of the host's cores less one for the services, among the Paper and Live runners running with it.
RUNNER_CPUS = "2"
LIVE_LABEL = "trade.live"  # live/host.py LABEL: a Live run's runner and egress
USAGE_SECONDS = 30  # how long a listing reuses the containers' memory use; a start reads it afresh
EGRESS_PORT = 3128
STOP_SECONDS = 60  # the STOP file to SIGTERM: the runner cancels its orders and writes its summary
STOP_KILL_SECONDS = container.PAPER_STOP_SECONDS  # SIGTERM to SIGKILL
DOCKER_SECONDS = 120
EGRESS_START_SECONDS = 3
LOG_TAIL_LINES = "20000"
LABEL = "trade.paper"
CRASH_RESTARTS, CRASH_WINDOW = 3, 3600  # resume: recovery attempts of one source per window (seconds)


def _docker(*argv: str, timeout: float = DOCKER_SECONDS) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *argv], capture_output=True, check=False, timeout=timeout,
                              env=container.docker_env())
    except subprocess.TimeoutExpired as exc:
        raise refuse("RUNTIME_UNAVAILABLE", f"docker {argv[0]} did not finish within {timeout:g} s",
                     missing=("docker",)) from exc
    except OSError as exc:
        raise refuse("RUNTIME_UNAVAILABLE", f"the docker client could not run ({exc}): Paper runs in containers, so "
                                            "Docker must be installed and running", missing=("docker",)) from exc


def _checked(*argv: str, timeout: float = DOCKER_SECONDS) -> str:
    found = _docker(*argv, timeout=timeout)
    if found.returncode:
        command = " ".join(argv[:2] if argv[0] == "network" else argv[:1])  # `docker network create`, `docker run`
        raise refuse("RUNTIME_UNAVAILABLE", f"docker {command} failed: {found.stderr.decode(errors='replace').strip()}",
                     missing=("docker",))
    return found.stdout.decode(errors="replace")


def _present(names_: list[str], *argv: str) -> str:
    """What `docker <argv>` prints of these containers, without those removed since they were listed: a run's end
    removes its containers while a listing or another run's start reads them (#6384), and Docker does not always name
    them (`stats`: a bare EOF for each, #6426). With none gone the failure is Docker's."""
    while names_:
        try:
            return _checked(*argv, *names_)
        except Refusal:
            there = {item["Names"] for item, _ in _ps("--all")}
            if there.issuperset(names_):
                raise
            names_ = [name for name in names_ if name in there]
    return ""


def limits(names_: list[str]) -> int:
    """The memory limits of these containers together, in MiB."""
    return sum(_limits(names_).values())


def _limits(names_: list[str]) -> dict[str, int]:
    """Each container's memory limit in MiB, 0 for one gone since."""
    found = _present(names_, "container", "inspect", "--format", "{{.Name}} {{.HostConfig.Memory}}")
    return dict.fromkeys(names_, 0) | {name.lstrip("/"): int(value) // (1024 * 1024) for name, value in (line.split() for line in found.splitlines() if line.strip())}


def host_runs() -> list[dict]:
    """The Paper and Live containers running on the Docker host, of every ledger: {name, kind (paper or live), role, labels}."""
    return [{"name": item["Names"], "kind": kind, "role": labels[f"{label}.role"], "labels": labels}
            for item, labels in _ps("--filter", "status=running")
            for kind, label in (("paper", LABEL), ("live", LIVE_LABEL)) if f"{label}.role" in labels]


def _ps(*args: str) -> list[tuple[dict, dict[str, str]]]:
    """`docker ps --no-trunc` with `args`: each container's JSON and its labels."""
    found = [json.loads(line) for line in _checked("ps", "--no-trunc", *args, "--format", "{{json .}}").splitlines()]
    return [(item, dict(pair.split("=", 1) for pair in item.get("Labels", "").split(",") if "=" in pair))
            for item in found]


_used: dict = {}  # containers -> (monotonic time, reading): one entry, read whole beside another listing


def _usage(names_: list[str], fresh: bool) -> dict[str, int]:
    """Each running container's memory use now in MiB (`docker stats`: without the inactive page cache); a listing
    (`fresh` False) reuses a reading up to USAGE_SECONDS old."""
    key = tuple(sorted(names_))
    if not key:
        return {}
    if not fresh and (hit := _used.get(key)) and time.monotonic() - hit[0] < USAGE_SECONDS:
        return hit[1]
    found = _present(list(key), "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}")
    value = {}
    for line in found.splitlines():
        if line.strip():
            name, _, usage = line.partition(" ")
            try:
                value[name] = container.size_bytes(usage.split("/")[0]) // (1024 * 1024)
            except ValueError as exc:
                raise refuse("RUNTIME_UNAVAILABLE", f"docker stats printed {line!r}", missing=("docker",)) from exc
    _used.clear()
    _used[key] = time.monotonic(), value
    return value


def memory_state(present: list[dict], paused: Collection[int] = (), fresh: bool = True) -> dict:
    """This ledger's paper memory in MiB, from its containers `present` and the Paper and Live containers running on
    the host: what this ledger's running containers and those of its `paused` runs (paused_runs: their resume takes
    them back) reserve (their limits), the host's available memory, what a release handoff keeps (`headroom`), what a
    Live daily comparison keeps (`live`), how much the running Paper and Live containers may still grow (`growth`),
    what a new run may reserve (`free`), what this ledger's runs could reserve with every one stopped (`room`), the
    manual cap (`budget`, TRADE_PAPER_MEMORY; BUDGET_DEFAULT where the host cannot be read), the least a run needs
    (`smallest`) and, when even that does not fit, why and what frees room (`full`, as admit refuses it; the page
    shows it as is)."""
    mine = [item["name"] for item in present if item["running"] or item["paper_id"] in paused]
    host = _meminfo()
    cap = budget()
    state: dict = {"budget": cap, "host_total": None, "host_available": None, "headroom": RELEASE_MEMORY_MIB,
                   "live": 0, "growth": 0}
    if host is None:
        state["budget"] = cap if cap is not None else mib(BUDGET_DEFAULT)
        reserved = limits(mine)
        free, room = state["budget"] - reserved, state["budget"]
    else:
        running = host_runs()
        names_ = sorted({*mine, *(item["name"] for item in running)})
        caps = _limits(names_)
        used = _usage([item["name"] for item in running], fresh)
        reserved = sum(caps[name] for name in mine)
        state["live"], state["live_age_unknown"] = live_reserve([(caps[item["name"]], item.get("labels") or {}) for item in running
                                                                 if item["kind"] == "live" and item["role"] == "runner"], time.time_ns())
        # A paused run uses nothing now and may take its whole limit back; a running container its limit less its use.
        state["growth"] = sum(max(caps[name] - used.get(name, 0), 0) for name in names_)
        state |= {"host_total": host["MemTotal"], "host_available": host["MemAvailable"]}
        free = host["MemAvailable"] - RELEASE_MEMORY_MIB - state["live"] - state["growth"]
        room = free + reserved  # with every run of this ledger stopped: their use and growth come back
        if cap is not None:
            free, room = min(free, cap - reserved), min(room, cap)
    smallest = mib(runner_memory(1)) + mib(EGRESS_MEMORY)
    state |= {"reserved": reserved, "free": max(free, 0), "room": max(room, 0), "smallest": smallest}
    return state | {"full": shortfall(smallest, state)}


def admit(need: int, present: list[dict], paused: Collection[int] = ()) -> None:
    """Refuses a run that would reserve `need` MiB beyond what the host derives for it (memory_state)."""
    state = memory_state(present, paused)
    if why := shortfall(need, state):
        raise refuse("PAPER_MEMORY_FULL", f"this run needs {need} MiB; {why}",
                     expected=f"at most {state['free']} MiB for a new run")


def runner_cpus() -> str:
    """A new runner's CPU limit: RUNNER_CPUS, or where the host can be read its share of the host's cores less one
    among the Paper and Live runners running with it, whichever is more, at most every core."""
    cores = os.cpu_count()
    if _meminfo() is None or not cores:
        return RUNNER_CPUS
    runners = sum(1 for item in host_runs() if item["role"] == "runner")
    share = min(cores, max(float(RUNNER_CPUS), (cores - 1) / (runners + 1)))
    return f"{share:.2f}".rstrip("0").rstrip(".")


# The runner takes its input start T itself, the first whole minute at least 30 s after it boots
# (engine.warmup_venue.start_at): T falls within this long after a start's clock reading, the declaration, the egress wait
# and the runner's boot included, and up to a minute's wait for the request budget (engine.warmup_read.start).
# A start judges the universe from its reading to this bound, as the runner judges T.
INPUT_START_WITHIN_NS = 210 * 10**9


def ledger_key(profile: db.LedgerProfile) -> str:
    """The label value that tells one ledger's paper containers from another's on the same Docker host."""
    return hashlib.sha256(f"{profile.service_root.resolve()}\0{profile.database}".encode()).hexdigest()[:12]


def names(profile: db.LedgerProfile, paper_id: int) -> dict[str, str]:
    base = f"trade-paper-{ledger_key(profile)}-{paper_id}"
    return {"network": base, "runner": base + "-runner", "egress": base + "-egress"}


def run_dir(profile: db.LedgerProfile, paper_id: int) -> Path:
    return profile.service_root / "paper" / profile.database / str(paper_id)


def containers(profile: db.LedgerProfile) -> list[dict]:
    """This ledger's paper containers: {name, paper_id, role, source_sha256, running}."""
    return [{"name": item["Names"], "paper_id": int(labels.get(f"{LABEL}.id", "0")),
             "role": labels.get(f"{LABEL}.role"), "source_sha256": labels.get(f"{LABEL}.source"),
             "running": item.get("State") == "running"}
            for item, labels in _ps("--all", "--filter", f"label={LABEL}.ledger={ledger_key(profile)}")]


def _source_running(present: list[dict], source_sha256: str) -> bool:
    """A runner of this source is running among the containers `present`. A held run (engine.paper: a source without
    the recovery protocol, resumed holding a position) is one, so the source starts no other run until it is flat,
    however long its stops and targets take."""
    return any(item["source_sha256"] == source_sha256 for item in present
               if item["role"] == "runner" and item["running"])


def resumable(profile: db.LedgerProfile, paper_id: int) -> bool:
    """Whether the ended, unsealed run `paper_id` is paused, for the daemon to resume rather than seal. A run continues
    only from a clean checkpoint, which `resume` needs: a pause (SIGTERM/SIGINT) or an interruption before the summary
    that left one. A source without the recovery protocol leaves one only while it holds a position (it is then held,
    engine.paper); a flat one cancels its orders and cuts none, so `resume` would refuse it forever (finding
    20261117-04). Every other end (STOP, duration, a runner refusal, the node stopping by itself, the end of a held
    run, an interruption or signal without a clean checkpoint, a kill at the memory limit) is sealed (#5621)."""
    output = run_dir(profile, paper_id) / "out"
    try:
        summary = json.loads((output / "summary.json").read_bytes())
    except (FileNotFoundError, ValueError):
        summary = None
    paused = checkpoint.paused(output) and (summary is None or summary.get("stop_reason") in ("SIGTERM", "SIGINT"))
    return paused and not (output / "STOP").exists() and not oom_killed(profile, paper_id)


def paused_runs(profile: db.LedgerProfile, present: list[dict]) -> set[int]:
    """The unsealed runs among the containers `present` whose runner stopped and that the daemon will resume
    (resumable): each keeps its source's one run (start) and the memory of its containers (memory_state)."""
    stopped = {item["paper_id"] for item in present if item["role"] == "runner" and not item["running"]}
    if not stopped:
        return set()
    with db.connect(profile, "reader") as conn:
        return {paper_id for paper_id in stopped
                if records.seal_of(conn, paper_id) is None and resumable(profile, paper_id)}


def write_months(market: dict, directory: Path, symbols: list[str], after: str) -> list[str]:
    """inputs/membership/<YYYY-MM>.json for each month after `after` (YYYY-MM) that the market's latest market day holds
    (market.universe.write_months). The running runner reads a month's file once the month has begun
    (engine.membership.Membership; coverage U9); a written file is never rewritten. Returns the months written."""
    from engine.membership import MONTHS
    from market import universe
    folder = directory / "inputs" / MONTHS
    folder.mkdir(exist_ok=True)
    return universe.write_months(market, folder, symbols, after)


def put_months(directory: Path, months: dict[str, bytes]) -> list[str]:
    """write_months with the files another computer read of its market (paper.remote_start)."""
    from engine.membership import MONTHS
    folder = directory / "inputs" / MONTHS
    folder.mkdir(exist_ok=True)
    written = sorted(month for month in months if not (folder / f"{month}.json").exists())
    for month in written:
        atomic_write(folder / f"{month}.json", months[month])
    return written


def months(profile: db.LedgerProfile, market: dict, paper_id: int) -> dict:
    """paper months: a running run's new month files (write_months), for its declared contracts after its start month."""
    with db.connect(profile, "reader") as conn:
        row = records.read_paper_run(conn, paper_id)
    return {"paper_id": paper_id, "written": write_months(market, run_dir(profile, paper_id), list(row["symbols"]),
                                                          f"{row['created_at']:%Y-%m}")}


def later_months(market: dict, symbols: list[str]) -> dict[str, bytes]:
    """The month files after the current month the market holds already, for a run of `symbols` about to start."""
    from market import universe
    return universe.month_files(market, symbols, time.strftime("%Y-%m", time.gmtime()))


def prepared_months(directory: Path) -> list[str] | None:
    """The months a run another computer prepared has the files of, None for any other run: that computer sends it the
    next ones (paper.remote_start.months)."""
    from engine.membership import MONTHS
    return None if bound_terms(directory) is None else sorted(path.stem for path in (directory / "inputs" / MONTHS).glob("*.json"))


def held_months(market: dict) -> set[str]:
    """The months the market directory has a universe file of."""
    root = Path(market.get("root") or "")
    if not market.get("root") or not root.is_dir():
        raise refuse("MARKET_UNREACHABLE", f"the market directory {root} does not exist", missing=(str(root),))
    return {path.stem for path in (root / "universe_month").glob("*.parquet")}


def months_due(market: dict, directory: Path, after: str) -> list[str]:
    """The months after `after` (YYYY-MM) that the market directory has a universe file of (market.files: one
    universe_month/<YYYY-MM>.parquet a month) and the run's folder has no month file of: what `paper months` may
    write, once the latest market day holds them. Read from file names, without loading the market's readers."""
    from engine.membership import MONTHS
    held = held_months(market)
    written = {path.stem for path in (directory / "inputs" / MONTHS).glob("*.json")}
    return sorted(month for month in held - written if month > after)


def defaults(research: db.LedgerProfile, market: dict, candidate: str) -> dict:
    """paper defaults: the contracts of the candidate's last research replay the current month's universe holds, and
    the rest (`outside`); `last` None without a research replay."""
    with db.read_as_of(research) as conn:
        last = records.last_research_symbols(conn, strategies.read_candidate(conn, candidate)["source_sha256"])
    if last is None:
        return {"last": None}
    now = time.time_ns()
    absent = outside(selection(market, None, last["symbols"], now)[1]["membership"], last["symbols"], now)
    return {"last": last | {"symbols": [symbol for symbol in last["symbols"] if symbol not in absent], "outside": absent}}


def _terms(market: dict, market_day: str, symbols: list[str]) -> dict:
    """inputs/terms.json: each contract's terms at the market day, which the runner compares with the
    loaded contract (TERMS_CHANGED). A working input, not stored: the market day and contracts give it back."""
    from market import files, instrument
    opened = files.open_market(market, "reader")
    return {symbol: instrument.terms(opened, market_day, symbol) for symbol in symbols}


def _stopped(symbols: list[str]) -> dict[str, str] | None:
    """The contracts of `symbols` that Binance says are not trading, with its status: Nautilus's loader gives the runner no
    instrument for one, which ends the run TERMS_CHANGED. None when Binance does not answer."""
    from engine import klines  # loads Nautilus, which the daemon that imports this module does not
    from engine.contract_terms import not_trading
    try:
        return not_trading(klines.contracts(None), symbols)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):  # the network, or an answer without its contracts
        return None


def _run_containers(identity: dict, profile: db.LedgerProfile, row: dict, entry_class: str, directory: Path,
                    memory: str, duration_seconds: int | None, stopped: dict[str, str] | None = None) -> dict[str, str]:
    named = names(profile, row["paper_id"])
    labels = {f"{LABEL}.ledger": ledger_key(profile), f"{LABEL}.id": str(row["paper_id"]),
              f"{LABEL}.source": row["source_sha256"]}
    _checked("network", "create", "--internal", "--label", f"{LABEL}.ledger={ledger_key(profile)}",
             "--label", f"{LABEL}.id={row['paper_id']}", named["network"])
    egress = container.paper_command(identity, [(directory / "egress", container.REPORTS, False)], "engine.egress",
                                     ["--port", str(EGRESS_PORT), "--log", f"{container.REPORTS}/egress.log"],
                                     name=named["egress"], network=named["network"], memory=EGRESS_MEMORY,
                                     labels={**labels, f"{LABEL}.role": "egress"})
    _checked(*egress[1:])
    _checked("network", "connect", "bridge", named["egress"])
    time.sleep(EGRESS_START_SECONDS)
    if not _running(named["egress"]):
        raise refuse("RUNTIME_UNAVAILABLE", "the egress proxy exited at start: " + _logs(named["egress"]).decode(
            errors="replace")[-2000:], missing=(named["egress"],))
    fees = row["config"]["fees"]
    argv = ["--strategy-file", "/inputs/strategy.py", "--strategy-class", entry_class,
            "--strategy-sha256", row["source_sha256"], "--symbols", *row["symbols"],
            "--universe", "/inputs/universe.json", "--output", container.REPORTS,
            "--maker-fee", fees["maker"], "--taker-fee", fees["taker"], "--leverage", row["config"]["leverage"],
            "--terms", "/inputs/terms.json",
            "--proxy-url", f"http://{named['egress']}:{EGRESS_PORT}"]
    if duration_seconds is not None:
        argv += ["--duration-seconds", str(duration_seconds)]
    if stopped:
        argv += ["--left-out", *(f"{symbol}={status}" for symbol, status in stopped.items())]
    runner = container.paper_command(identity, [(directory / "inputs", "/inputs", True),
                                                (directory / "out", container.REPORTS, False)], "engine.paper", argv,
                                     name=named["runner"], network=named["network"], memory=memory,
                                     labels={**labels, f"{LABEL}.role": "runner"}, cpus=runner_cpus())
    _checked(*runner[1:])
    return named


def recovery_diverges(market: dict, market_day: str, source: bytes, entry_class: str, identity: dict,
                      symbols: list[str], leverage: str) -> None:
    """The recovery check (engine.recovery): the source replayed on its image over `symbols` from the day before
    `market_day` to its first hour, after the 1-minute bars and funding (at most 8 h apart) its WARMUP declares, then
    recovered as Paper recovers it at the day's close (`--recovery-check`), as no trial (replay.entry.replay_unrecorded).
    PAPER_RECOVERY_DIVERGES when the recovered replay's orders differ; PAPER_RECOVERY_UNCHECKED without that verdict."""
    import tempfile
    from datetime import UTC, datetime, timedelta
    from engine.config import utc_text
    from registration import seams
    from crosscheck import rerun
    from replay import entry
    from shared import clock
    start = clock.moment_ns(datetime.fromisoformat(market_day).replace(tzinfo=UTC) - timedelta(days=1))
    end, declared, image_ref = start + 25 * 3600 * 10**9, seams.current.declared_warmup(identity, source, entry_class), \
        identity["image_ref"]
    first = start - max(declared.get("1-MINUTE", 0) * 60, declared.get("FUNDING", 0) * 8 * 3600) * 10**9
    argv = ["--symbols", *symbols, "--start", utc_text(first), "--trade-start", utc_text(start), "--end",
            utc_text(end), "--execution", "bars", "--leverage", leverage, "--recovery-check"]
    scratch = Path(tempfile.mkdtemp(prefix="paper-recovery-check-"))

    def replayed(path: Path) -> dict:
        # Its stages limited as a comparison's are (#6271), not to the whole stage limit; no fills counted: a day's
        # are within the limit's headroom, and a stage killed at it is replayed again at the whole limit.
        return entry.replay_unrecorded(entry.Unrecorded(
            market=market, at=market_day, source=source, entry_class=entry_class, runtime=image_ref, argv=argv,
            name=f"trade-paper-recovery-check-{uuid.uuid4().hex[:8]}",
            memory=rerun.stage_memory(len(symbols), 0, rerun.kline_periods(declared))), path)
    try:
        found = replayed(scratch / "replay")
        while flag := rerun.unserved([str(item) for item in found["problems"]], argv):
            argv = [*argv, flag]
            found = replayed(scratch / flag[2:])
        problems = found["problems"]
        # The runner records the refusal as a runtime failure of its recovery_check stage (engine.run.main).
        diverged = [item for item in problems if "RECOVERY_DIVERGES" in str(item.get("message", ""))]
        if diverged:
            raise refuse("PAPER_RECOVERY_DIVERGES", f"a replay recovered as Paper recovers it made other decisions "
                                                    f"than the uninterrupted one: {str(diverged[0].get('message', ''))[:2000]}")
        if found["status"] != "passed":  # the stages' stderr goes with the scratch directory: its tail is said (#5400)
            raise refuse("PAPER_RECOVERY_UNCHECKED", "the recovery check's replay did not reach its verdict: "
                         + "; ".join(f"{item.get('code')}: {str(item.get('message', ''))[:300]} "
                                     f"({str(item.get('locator'))[:500]})" for item in problems[:5])
                         + "".join(f"\n\nThe {stage} stage's stderr ended:\n{text}" for stage in ("native", "audit")
                                   if found.get("path") and (text := entry.stage_stderr_tail(found["path"], stage))))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _running(name: str) -> bool:
    found = _docker("inspect", "--format", "{{.State.Running}}", name)
    return found.returncode == 0 and found.stdout.strip() == b"true"


def _state(name: str) -> dict | None:
    """The container's State (ExitCode, OOMKilled, FinishedAt, ...), or None once it is gone."""
    found = _docker("inspect", "--format", "{{json .State}}", name)
    return json.loads(found.stdout) if found.returncode == 0 else None


def oom_killed(profile: db.LedgerProfile, paper_id: int) -> bool:
    """Whether the runner was killed at its memory limit (OOMKilled, or its parent's exit status: Docker may leave the
    flag false, #5107): an end to seal OUT_OF_MEMORY, never to resume into the same limit."""
    state = _state(names(profile, paper_id)["runner"])
    return bool(state and (state.get("OOMKilled") or state.get("ExitCode") == signals.MEMORY_LIMIT_EXIT))


def _logs(name: str) -> bytes:
    found = _docker("logs", "--tail", LOG_TAIL_LINES, name)
    return found.stdout + found.stderr if found.returncode == 0 else b""


def _remove(profile: db.LedgerProfile, paper_id: int) -> None:
    named = names(profile, paper_id)
    _docker("rm", "--force", named["runner"])
    _docker("rm", "--force", named["egress"])
    if (found := _docker("network", "rm", named["network"])).returncode and \
            _docker("network", "inspect", named["network"]).returncode == 0:  # #4788: a bridge never given back
        raise RuntimeError(f"paper run {paper_id}'s network could not be removed: {found.stderr.decode(errors='replace')}")


def _collect(profile: db.LedgerProfile, paper_id: int) -> None:
    """Remove what a sealed run left on the host; its directory goes last, so a failed removal is retried."""
    _remove(profile, paper_id)
    if any(item["paper_id"] == paper_id for item in containers(profile)):
        raise RuntimeError(f"paper run {paper_id}'s containers could not be removed")
    shutil.rmtree(run_dir(profile, paper_id), ignore_errors=True)


def leverage_given(value) -> str:
    try:
        return leverage_of(value)  # as the runner checks it
    except RuntimeRefusal as exc:
        raise refuse("USAGE_ERROR", str(exc)) from exc


def scope_of(symbols: list[str] | None, pool: bool) -> str:
    """How a start chooses its contracts: as its declaration keeps it (paper_run.config `scope`)."""
    return "symbols" if symbols is not None else "pool" if pool else "last"


@serialized
def start(profile: db.LedgerProfile, market: dict, at: str | None, candidate: str, symbols: list[str] | None,
          runtime: str | None, duration_seconds: int | None = None,
          op_id: str | None = None, *, research: db.LedgerProfile, research_at: str | None = None,
          leverage: str = ACCOUNT_CONTRACT["default_leverage"], pool: bool = False) -> dict:
    """paper start: copy a published candidate's source from the research ledger `research` (at `research_at`,
    default its head), declare one run of it at a Binance leverage on the contracts prepare() chooses, once it has
    checked them, and start its containers."""
    leverage = leverage_given(leverage)
    if duration_seconds is not None and duration_seconds < 1:
        raise refuse("USAGE_ERROR", "--duration-seconds must be positive")
    asked = {"duration_seconds": duration_seconds, "candidate": candidate, "leverage": leverage,
             "scope": scope_of(symbols, pool)}
    if prior := _declared(profile, op_id, asked, symbols):
        return prior
    # Every refusal that needs no write comes before the source copy, so a refused start leaves the Paper
    # database as it was (write_status not_written is then true).
    room = Room(profile, candidate)
    identity, given = prepare(market, at, candidate, symbols, runtime, room, research=research,
                              research_at=research_at, leverage=leverage, pool=pool)
    return _launch(profile, identity, given, op_id, duration_seconds, lambda directory: write_months(
        market, directory, given["symbols"], time.strftime("%Y-%m", time.gmtime())))


def _declared(profile: db.LedgerProfile, op_id: str | None, asked: dict, symbols: list[str] | None) -> dict | None:
    """The answer of a start operation declared before, None for a new one; OP_ID_CONFLICT when it asked otherwise."""
    with db.connect(profile, "reader") as conn:
        prior = records.paper_start_of(conn, op_id) if op_id else None
    if prior is None:
        return None
    if {key: prior["config"].get(key) for key in asked} != asked or symbols not in (None, prior["symbols"]):
        raise refuse("OP_ID_CONFLICT", "this start operation already names another candidate, leverage, "
                                       "duration, contracts or way of choosing them")
    return {"paper_id": prior["paper_id"], "candidate": prior["config"].get("candidate"),
            "symbols": prior["symbols"], "image_ref": prior["image_ref"],
            "write_status": "replayed", "directory": str(run_dir(profile, prior["paper_id"]))}


class Room:
    """Whether this host takes a new run of `candidate`, asked as prepare() learns it: a source has one run at a time,
    and the run's memory must fit (admit)."""

    def __init__(self, profile: db.LedgerProfile, candidate: str):
        self.profile, self.candidate = profile, candidate

    def source(self, source_sha256: str) -> None:
        self.present = containers(self.profile)
        self.paused = paused_runs(self.profile, self.present)
        if _source_running(self.present, source_sha256) or any(
                item["paper_id"] in self.paused and item["source_sha256"] == source_sha256 for item in self.present):
            raise refuse("PAPER_RUN_ACTIVE", f"{self.candidate} already has a running or paused paper run",
                         missing=(self.candidate,))

    def memory(self, need: int) -> None:
        admit(need, self.present, self.paused)


def reservation(contracts: int) -> int:
    """What a run of this many contracts reserves in MiB: its runner's and its egress proxy's limits."""
    return mib(runner_memory(contracts)) + mib(EGRESS_MEMORY)


def prepare(market: dict, at: str | None, candidate: str, symbols: list[str] | None, runtime: str | None, room, *,
            research: db.LedgerProfile, research_at: str | None, leverage: str, pool: bool) -> tuple[dict, dict]:
    """What a start needs of the research ledger and the market, on this computer whichever machine runs it
    (paper.remote_start): the runtime's identity, and the candidate's source, its contracts with their membership and
    terms, and what the start declares. The contracts are `symbols`, else the pool (`pool`), else those of its last
    research replay; one that does not trade on Binance is refused when `symbols` names it, as Live refuses it, and
    left out of the others, as a replay gives none an instance that terminated before its window (`not_trading`, with
    Binance's status; null: Binance did not answer). Refused if a replay of the market's last two days recovered as
    Paper recovers it changes its decisions, or if `room` (Room, or another machine's) does not take the run."""
    with db.read_as_of(research, research_at) as source:
        runnable = strategies.read_runnable(source, candidate)
        if symbols is None and not pool:
            if (last := records.last_research_symbols(source, runnable["source_sha256"])) is None:
                raise refuse("NO_LAST_REPLAY", f"{candidate} has no research replay to take contracts from")
            chosen_from = last["symbols"]
        else:
            chosen_from = symbols
    require_recovery(candidate, runnable["source"])
    identity = image.resolve(runtime or image.EXECUTION, execution=True)
    room.source(runnable["source_sha256"])
    now = time.time_ns()
    latest = now + INPUT_START_WITHIN_NS  # the runner's input start is in [now, latest] (#4115)
    market_day, membership, chosen = selection(market, at, chosen_from, now, latest)
    require_members(membership, chosen, now)
    stopped = _stopped(chosen)
    if stopped and (symbols is not None or len(stopped) == len(chosen)):
        raise refuse("PAPER_INSTRUMENT", "not trading on Binance now: " + ", ".join(
            f"{symbol} is {status}" for symbol, status in stopped.items()), missing=tuple(stopped))
    chosen = [symbol for symbol in chosen if symbol not in (stopped or {})]
    terms = _terms(market, market_day, chosen)
    room.memory(reservation(len(chosen)))
    recovery_diverges(market, market_day, runnable["source"], runnable["entry_class"], identity, chosen, leverage)
    return identity, {"candidate": candidate, "source": runnable["source"], "source_sha256": runnable["source_sha256"],
                      "entry_class": runnable["entry_class"], "symbols": chosen, "not_trading": stopped,
                      "market_day": market_day, "membership": membership, "terms": terms, "leverage": leverage,
                      "scope": scope_of(symbols, pool)}


def require_recovery(candidate: str, source: bytes) -> None:
    if unnamed := strategies.unnamed_recovery(source):
        raise refuse("PAPER_RECOVERY_UNDECLARED",
                     f"{candidate} does not declare Paper recovery (its source never names "
                     f"{', '.join(unnamed)}), so a release, host restart or stall would end or hold its run",
                     missing=tuple(unnamed))


def require_members(membership: dict, symbols: list[str], now: int) -> None:
    """Every contract is in the universe from now to the run's latest input start."""
    if absent := outside(membership["membership"], symbols, now, now + INPUT_START_WITHIN_NS):
        raise refuse("PAPER_NOT_IN_UNIVERSE",
                     f"{len(absent)} of the {len(symbols)} contracts are not in the universe from now to the run's "
                     f"input start: {', '.join(absent)}", missing=tuple(absent))


@serialized
def start_prepared(profile: db.LedgerProfile, given: dict, image_ref: str, runtime: str | None, op_id: str,
                   months: dict[str, bytes]) -> dict:
    """Start here what another computer prepared on `image_ref` (prepare; paper.remote_start.read checked its form),
    which must be this host's own `runtime`: the recovery check ran on it. This host reads
    no research ledger and no market for it, and checks what is its own to know, whether the source runs here, its
    memory and the start's membership now."""
    asked = {"duration_seconds": None, "candidate": given["candidate"], "leverage": leverage_given(given["leverage"]),
             "scope": given["scope"]}
    if prior := _declared(profile, op_id, asked, given["symbols"] if given["scope"] == "symbols" else None):
        return prior
    require_recovery(given["candidate"], given["source"])
    require_members(given["membership"], given["symbols"], time.time_ns())
    identity = image.resolve(runtime or image.EXECUTION, execution=True)
    if identity["image_ref"] != image_ref:
        raise refuse("EXEC_MACHINE_VERSION", "this machine's runtime image changed while the start was prepared")
    room = Room(profile, given["candidate"])
    room.source(given["source_sha256"])
    room.memory(reservation(len(given["symbols"])))
    return _launch(profile, identity, given, op_id, None, lambda directory: put_months(directory, months), prepared=True)


def _launch(profile: db.LedgerProfile, identity: dict, given: dict, op_id: str | None, duration_seconds: int | None,
            months: Callable[[Path], object], prepared: bool = False) -> dict:
    """Copy the prepared source, declare its run and start its containers; `months` writes the later months' files.
    `prepared`: by another computer, so a resume here has no market to compare its terms with (bind)."""
    from market.instrument import ASSUMED
    require_held(profile)
    records.copy_source(profile, given)
    chosen, market_day, memory = given["symbols"], given["market_day"], runner_memory(len(given["symbols"]))
    config = {"execution": "paper-bars", "fees": {"maker": ASSUMED["maker_fee"], "taker": ASSUMED["taker_fee"]},
              "universe_rule": given["membership"]["universe_rule"], "memory": memory,
              "duration_seconds": duration_seconds,
              **{key: given[key] for key in ("candidate", "leverage", "scope")}}
    with db.connect(profile, "writer") as conn:
        row = records.open_paper_run(conn, given["source_sha256"], identity["image_ref"], chosen, market_day, config,
                                     op_id or f"paper-start:{uuid.uuid4().hex}")
    directory = run_dir(profile, row["paper_id"])
    if row["write_status"] == "replayed":
        return {"paper_id": row["paper_id"], "write_status": "replayed", "directory": str(directory)}
    try:  # from the declaration on, every failure seals START_FAILED
        for part in ("inputs", "out", "egress"):
            (directory / part).mkdir(parents=True, exist_ok=False)
        (directory / "inputs" / "strategy.py").write_bytes(given["source"])
        (directory / "inputs" / "universe.json").write_text(json.dumps(given["membership"], sort_keys=True), encoding="utf-8")
        (directory / "inputs" / "terms.json").write_text(json.dumps(given["terms"], sort_keys=True), encoding="utf-8")
        months(directory)
        bind(row, directory, prepared)
        launched(directory, "start")
        named = _run_containers(identity, profile, row, given["entry_class"], directory, memory, duration_seconds,
                                given["not_trading"])
    except Exception as exc:
        # The declaration is written: whatever sealing or its cleanup raises, the answer stays written.
        try:
            seal(profile, row["paper_id"], start_error=f"{type(exc).__name__}: {exc}")
            then = "was sealed with START_FAILED"
        except Exception as failed:
            then = f"could not be sealed or cleaned up ({type(failed).__name__}: {failed})"
        raise refuse("PAPER_START_FAILED", f"paper run {row['paper_id']} did not start and {then}: {exc}",
                     missing=(str(row["paper_id"]),), write_status="written") from exc
    return {"paper_id": row["paper_id"], "candidate": given["candidate"], "source_sha256": row["source_sha256"],
            "image_ref": identity["image_ref"], "symbols": chosen, "not_trading": given["not_trading"],
            "market_day": market_day, "directory": str(directory), "containers": named,
            "ledger_commit": row["ledger_commit"], "write_status": row["write_status"]}


def seal(profile: db.LedgerProfile, paper_id: int, start_error: str | None = None) -> dict:
    """paper seal: capture an ended run into the Paper database, then remove its containers and network. The funding
    settlements Binance published for it are read first, without the lifecycle lock (#4787: one request per contract
    and page of MARK minutes, too many to read while the lock keeps other operations waiting); the capture under the
    lock reads only those its run's directory asks for beyond them. A run's own lock, held from that read to the seal,
    has a second seal of it wait and then find it sealed instead of reading them again."""
    if start_error:  # under start's lifecycle lock, which the run's own lock is never taken inside
        return _seal(profile, paper_id, start_error, None)
    with operation(profile, f"paper-seal-{paper_id}"):
        return _seal(profile, paper_id, None, _published(profile, paper_id))


def _published(profile: db.LedgerProfile, paper_id: int) -> dict[tuple, list] | None:
    """The answers of the published-settlement requests run_journal.capture makes for the run as its directory stands
    (None for a run sealed or still running): its journal and stop read as capture reads them. A request capture makes
    otherwise it asks Binance itself, so what is sealed never depends on these."""
    with db.connect(profile, "reader") as conn:
        records.read_paper_run(conn, paper_id)
        if records.seal_of(conn, paper_id) is not None:
            return None
    if _running(names(profile, paper_id)["runner"]):
        return None
    out = run_dir(profile, paper_id) / "out"
    try:
        stopped = json.loads((out / "summary.json").read_bytes()).get("stopped_ns")
    except (OSError, ValueError, AttributeError):
        stopped = None
    read = run_journal.Reading.of(run_journal.JournalFile(out / "events.jsonl"))
    asked: dict[tuple, list] = {}
    run_journal.published_settlements(read, stopped or (read.last["wall_ns"] if read.last else None), asked)
    return asked


@serialized
def _seal(profile: db.LedgerProfile, paper_id: int, start_error: str | None, asked: dict[tuple, list] | None) -> dict:
    with db.connect(profile, "reader") as conn:
        row = records.read_paper_run(conn, paper_id)
        stored = records.seal_of(conn, paper_id)
    if stored is not None:  # a new capture would differ: the seal stands, and what the run left goes
        _collect(profile, paper_id)
        return {"paper_id": paper_id, "seal": stored, "write_status": "replayed"}
    named = names(profile, paper_id)
    if _running(named["runner"]):
        raise refuse("PAPER_RUN_ACTIVE", f"paper run {paper_id} is still running; stop it first",
                     missing=(str(paper_id),))
    directory = run_dir(profile, paper_id)
    runner_log = start_error.encode() if start_error else _logs(named["runner"])
    state = None if start_error else _state(named["runner"])
    files = run_journal.capture(row, directory / "out", directory / "egress" / "egress.log", runner_log,
                            state.get("ExitCode") if state else None, start_failed=start_error is not None,
                            oom_killed=state is not None and oom_killed(profile, paper_id), asked=asked)
    require_held(profile)
    with db.connect(profile, "writer") as conn:
        sealed = records.seal_paper_run(conn, paper_id, files)
    require_held(profile, "written")  # the daemon's next seal collects what the run left
    _collect(profile, paper_id)
    return {"paper_id": paper_id, **sealed}


def launches(path: Path, stored: bytes | None = None) -> list[dict]:
    found: list[dict] = []
    try:
        data = path.read_bytes() if stored is None else stored  # a sealed run's, its directory removed (_collect)
    except FileNotFoundError:
        return found
    for raw in data.splitlines():
        try:
            value = json.loads(raw)
            if value.get("action") in ("start", "resume") and type(value.get("wall_ns")) is int:
                found.append(value)
        except (ValueError, AttributeError):
            continue
    return found


@serialized
def resume(profile: db.LedgerProfile, market: dict, paper_id: int) -> dict:
    """Restart the unsealed run `paper_id` from its native checkpoint, with every original input unchanged: the
    strategy source, the identity the checkpoint binds, the pinned container, and the contract terms, re-exported
    from the market at the run's market day and compared with inputs/terms.json (CF-18: a terms file changed on the
    host would otherwise be read silently on restart; a run another computer prepared is compared with the terms bound
    at its start, for want of a market here). PAPER_RECOVERY_UNAVAILABLE otherwise."""
    with db.connect(profile, "reader") as conn:
        row = records.read_paper_run(conn, paper_id)
        if records.seal_of(conn, paper_id) is not None:
            raise refuse("PAPER_RECOVERY_UNAVAILABLE", "a sealed run is immutable and cannot be resumed")
        tried = [launches(run_dir(profile, old["paper_id"]) / "out" / "launches.jsonl", None if old["seal"] is None else
                          records.paper_files(conn, old["paper_id"], "launches.jsonl").get("launches.jsonl", b""))
                 for old in records.paper_runs(conn) if old["source_sha256"] == row["source_sha256"]]
    directory = run_dir(profile, paper_id)
    if (directory / "out" / "STOP").exists():
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the user stopped this run; recovery is not a new start")
    named = names(profile, paper_id)
    if _running(named["runner"]):
        return {"paper_id": paper_id, "write_status": "replayed", "state": "running"}
    if oom_killed(profile, paper_id):
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the runner was killed at its memory limit; a restart would run "
                                                   "into the same limit, so the run is sealed (paper seal), not resumed")
    try:
        universe = (directory / "inputs" / "universe.json").read_bytes()
        source = (directory / "inputs" / "strategy.py").read_bytes()
    except OSError as exc:
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the run's original inputs are missing or unreadable") from exc
    expected = recovery_identity(row, universe)
    if hashlib.sha256(source).hexdigest() != row["source_sha256"]:
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the run's original strategy input has changed")
    try:
        terms = (directory / "inputs" / "terms.json").read_bytes()
        held = json.loads(terms)
    except (OSError, ValueError):
        terms, held = b"", None
    if (bound := bound_terms(directory)) is not None:
        same = hashlib.sha256(terms).hexdigest() == bound
    else:
        same = held == json.loads(json.dumps(_terms(market, str(row["market_day"]), list(row["symbols"])), sort_keys=True))
    if not same:
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the run's terms input no longer matches the contract terms at "
                                                   f"its market day {row['market_day']}")
    try:
        checkpoint.read(directory / "out", expected)
    except RuntimeRefusal as exc:
        raise refuse(exc.code, str(exc).split(": ", 1)[1]) from exc  # its text starts with the code
    config = _docker("inspect", "--format", "{{json .Config}}", named["runner"])
    if config.returncode or json.loads(config.stdout).get("Image") != row["image_ref"]:
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the original pinned runner container is missing or changed")
    if _state(named["egress"]) is None:
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "the run's egress proxy container is missing")
    present = containers(profile)
    if _source_running(present, row["source_sha256"]):
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", "another run of this source is running")
    # The run takes back the memory its stopped containers were limited to (admit).
    admit(limits([name for name in (named["runner"], named["egress"]) if not _running(name)]), present,
          paused_runs(profile, present) - {paper_id})
    since = time.time_ns() - CRASH_WINDOW * 1_000_000_000
    attempts = sum(1 for found in tried for attempt in found
                   if attempt["action"] == "resume" and attempt["wall_ns"] >= since)
    if attempts >= CRASH_RESTARTS:
        raise refuse("PAPER_RECOVERY_UNAVAILABLE", f"this source reached {CRASH_RESTARTS} recovery attempts per hour")
    # Record before Docker: failures before the runner can journal still consume an attempt.
    require_held(profile)
    launched(directory, "resume")
    if not _running(named["egress"]):
        _checked("start", named["egress"])
    _checked("start", named["runner"])
    return {"paper_id": paper_id, "write_status": "written", "state": "resuming"}


def request_stop(profile: db.LedgerProfile, paper_id: int) -> dict:
    """Persist final user intent before HTTP acknowledges it, without the lifecycle lock; recovery never overrides STOP."""
    with db.connect(profile, "reader") as conn:
        records.read_paper_run(conn, paper_id)
        sealed = records.seal_of(conn, paper_id)
    if sealed is not None:
        return {"paper_id": paper_id, "state": "sealed", "write_status": "replayed"}
    out = run_dir(profile, paper_id) / "out"
    out.mkdir(parents=True, exist_ok=True)
    atomic_write(out / "STOP", b"")
    return {"paper_id": paper_id, "state": "stopping", "write_status": "written"}


def stop(profile: db.LedgerProfile, paper_id: int) -> dict:
    """paper stop: ask the runner to stop through its STOP file (it cancels its working orders, journals
    the cancels and writes its summary), SIGTERM it after STOP_SECONDS and SIGKILL after STOP_KILL_SECONDS
    more, then seal the run. SIGTERM is only the fallback: the node then shuts down on its own as well,
    and the strategy no longer receives the cancels (measured 2026-10-25). The seal takes the lifecycle lock again
    once its published settlements are read (seal); the STOP file keeps the run from being resumed in between."""
    _stop_runner(profile, paper_id)
    return seal(profile, paper_id)


@serialized
def _stop_runner(profile: db.LedgerProfile, paper_id: int) -> None:
    with db.connect(profile, "reader") as conn:
        records.read_paper_run(conn, paper_id)
    named = names(profile, paper_id)
    out = run_dir(profile, paper_id) / "out"
    if out.is_dir():  # a paused runner's too: neither `resume` nor the daemon starts it before the seal (resumable)
        (out / "STOP").touch()
    if _running(named["runner"]):
        try:
            _docker("wait", named["runner"], timeout=STOP_SECONDS)
        except Refusal as exc:
            if not isinstance(exc.__cause__, subprocess.TimeoutExpired):
                raise
            require_held(profile, "written")  # the STOP file above
            _checked("stop", "--time", str(STOP_KILL_SECONDS), named["runner"],
                     timeout=STOP_KILL_SECONDS + DOCKER_SECONDS)


@serialized
def delete(profile: db.LedgerProfile, paper_id: int) -> dict:
    """paper delete: remove what a sealed run left on the host (_collect), then the run from the Paper database
    (ledger.delete_paper_run). A removal that fails keeps the run, so the daemon's seal retries it (#4231); a run not
    sealed is left as it is and refused."""
    with db.connect(profile, "reader") as conn:
        sealed = records.seal_of(conn, paper_id) is not None
    if sealed:
        _collect(profile, paper_id)
    return records.delete_paper_run(profile, paper_id)


def listing(profile: db.LedgerProfile) -> dict:
    """paper list: every declared run with its state (running, ended, unsealed, sealed) and seal readings (`seal`, the whole
    seal.json, None until sealed)."""
    with db.connect(profile, "reader") as conn:
        rows = records.paper_runs(conn)
    present = containers(profile)
    live = {(item["paper_id"], item["role"]): item for item in present}
    runs = []
    for row in rows:
        runner = live.get((row["paper_id"], "runner"))
        state = ("sealed" if row["seal"] else "running" if runner and runner["running"]
                 else "ended" if runner else "unsealed")
        seal_row = row["seal"] or {}
        runs.append({"paper_id": row["paper_id"], "op_id": row["op_id"], "candidate": row["config"].get("candidate"),
                     "source_sha256": row["source_sha256"], "symbols": row["symbols"], "state": state,
                     # Its containers still on the host: a sealed run's are left over (paper serve collects them).
                     "months": None if row["seal"] else prepared_months(run_dir(profile, row["paper_id"])),
                     "containers": sorted(role for paper_id, role in live if paper_id == row["paper_id"]),
                     "created_at": row["created_at"], "image_ref": row["image_ref"],
                     "market_day": row["market_day"], "config": row["config"],
                     # The status under the current rule (run_journal.verdict), from the reasons sealed; the seal
                     # keeps the status it was sealed with.
                     "status": run_journal.verdict(seal_row.get("reasons")) if row["seal"] else None, "reasons": seal_row.get("reasons"),
                     "total_return": seal_row.get("total_return"), "max_drawdown": seal_row.get("max_drawdown"),
                     "seal": row["seal"]})
    return {"runs": runs, "running": sum(1 for run in runs if run["state"] == "running"),
            "memory": memory_state(present, paused_runs(profile, present), fresh=False)}
