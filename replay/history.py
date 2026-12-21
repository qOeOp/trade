"""A line's closing history test (`replay.history`).

Before a line closes, every candidate of its test (report.history.candidates: the sources with a passed research
run on it whose run carries economic evidence) is replayed over each segment of ledger.lines.history_segments: the veto segments (the years of four quarters before the
development period, counted back from its start), the period again as the control, the two-year holdout after it as one segment, and the
forward segment after the holdout. Each segment replays the
candidate's latest passed research run by its identity (source, image, configuration, instrument rule),
only over another window, on one market day, from zero position and the same starting balance; it is a
history trial, sealed as a run like any other. Candidates go by their development-period Sharpe, highest
first; a segment that already has a history run is skipped, so an interrupted test resumes. A segment whose latest
history run is invalid (an environment or transient failure, or the strategy's own audit failure) is replayed
again, once per call and after every segment without a run; the new trial supersedes the invalid one, which
stays in the ledger. Replays are deterministic, so a failure of the strategy's own fails again: a rerun whose export,
image and configuration all equal those of an invalid run that ran to its end and judged the strategy is skipped and
reported (`skipped`, _unchanged); it still runs once any of them differs or the invalid run did not settle or never
judged (interrupted, a host failure, a stage that did not start).

A defect of the engine's fills can make such a failure (#5317). The user may then move the line's test to an image that
corrects it (`line history --runtime`, owner 2026-12-17): once, whole and for good. Every segment of every candidate,
passed ones included, is replayed there (ledger.lines.history_plan), whose configuration may differ from the research
run's in the correction alone (_corrected).

Segments replay several at once, as many as Docker's memory has room for: each segment's stages are limited to its
`reservation`, a bound derived from its participant's research run and the stage memory measured on such replays
(docs/plans/history-width-20261205.zh.md), never more than runtime.container.STAGE_MEMORY_BYTES; a replay's stages
run one after another, so a segment starts while the limits of those running, in this test and in every other
line history on the host (_Reservations, #5662), and its own fit in the Docker engine's memory, less what its
containers held when it was last read with no segment running on the host and `MARGIN`; it waits otherwise, and
starts alone when none runs. A segment killed at a limit below the stage limit (STAGE_MEMORY_LIMIT) is replayed again at once at the
whole stage limit. The segments of one window, selection, lifecycle bundle and flags share one export into a fresh
directory, exported by the first of them to start and removed once the last has sealed (#4552: participants replay
one segment over the same inputs; their mounts are read-only), and each seals through replay.entry.seal, whose
ledger writes rerun on a concurrent commit; the segments start in the order above, those of one export together from the first of them, and what ran is returned in
that order whatever finished first.

One test runs on a line at a time (_line_lock). Its progress goes to stderr as it runs, each line with the time since
the test began, and at least every `HEARTBEAT` seconds while segments run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
import contextlib
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import date, timedelta
import fcntl
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

from ledger import db, evidence, execution, lines, sealed_runs, strategies, trials
from market import notices
from registration import inputs as registration_inputs, seams as registration_seams
from replay import entry, reproduce, seams
from report import history as report_history, measures
from runtime import container
from shared import clock, locks
from shared.errors import Refusal
from shared.refusals import refuse


# Docker's own memory beside its containers' (the engine, the VM kernel on Docker Desktop), kept free of replays.
MARGIN = 2**30
HEARTBEAT = 600.0  # seconds without a progress line at most while segments run
POLL = 10.0  # seconds between looks at the host's reservations while a segment waits for room in them


def _sharpe(conn: db.LedgerConnection, trial_id: int) -> float | None:
    return measures.derive_measures(measures.run_facts(conn, trial_id), wanted=("sharpe_365",))["sharpe_365"]["value"]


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


# A segment's stages are limited to HEADROOM times their measured peak (runtime.container.stage_peak).
HEADROOM = 2


def reservation(contracts: int, contract_months: int, fills: int, metrics: bool = False) -> int:
    """The memory limit of a bars replay's stages with `contracts` contracts, `contract_months` months of them in its
    window and `fills` fills, streaming metrics or not: HEADROOM times the measured bound, at most
    runtime.container.STAGE_MEMORY_BYTES."""
    return min(container.STAGE_MEMORY_BYTES, HEADROOM * container.stage_peak(contracts, contract_months, fills, metrics))


def _coverages(conn: db.LedgerConnection, items: list[dict]) -> dict[int, dict | None]:
    """The coverage receipt of each item's research run (execution.recorded_coverage), read once per run; None when
    it is unreadable."""
    found: dict[int, dict | None] = {}
    for trial_id in sorted({item["trial_id"] for item in items}):
        try:
            found[trial_id] = execution.recorded_coverage(conn, trial_id)
        except Refusal:
            found[trial_id] = None
    return found


def _needs(conn: db.LedgerConnection, items: list[dict], members: list[tuple[str, str]],
           coverages: dict[int, dict | None]) -> list[int]:
    """Each item's reservation: the contracts its replay loads and their months in its window (the run's named
    contracts in each month, or the pool's members of each month its window touches), whether it streams metrics and
    the fills its research run sealed, scaled up to a longer window, never down
    (a segment may trade more often than the run did on average). A quote or trade replay, which no measurement
    covers, a run whose fills or inputs are unreadable, and a segment replayed again after an invalid run (which may
    have been killed at its limit) get the whole stage memory limit. `coverages` are the runs' receipts
    (_coverages)."""
    runs = sealed_runs.load_runs(conn, {item["trial_id"] for item in items}, series=False, listing=True)
    needs = []
    for item in items:
        stored, window, given = runs.get(item["trial_id"]), item["window"], None
        coverage = coverages[item["trial_id"]]
        if coverage is not None:
            with contextlib.suppress(Refusal):
                given = execution.recorded_inputs(coverage)
        if not isinstance(stored, dict):
            stored = {"run": {"fingerprints": None}}
        fills = ((stored["run"]["fingerprints"] or {}).get("fills") or {}).get("rows")
        if (item["done"] is not None or given is None or given["include_quotes"] or given["include_trades"]
                or not isinstance(fills, int) or isinstance(fills, bool)):
            needs.append(container.STAGE_MEMORY_BYTES)
            continue
        trial = stored["trial"]
        longer = (window["trade_end"] - window["input_start"]) / (trial["trade_end"] - trial["input_start"])
        symbols = given["selection"].get("symbols")
        months = set(clock.month_names(clock.day_ms(window["input_start"].date()),
                                       clock.day_ms(window["trade_end"].date())))
        held = ([(month, symbol) for month in months for symbol in symbols] if symbols is not None
                else [(month, symbol) for month, symbol in members if month in months])
        needs.append(reservation(len({symbol for _, symbol in held}), len(held),
                                 math.ceil(fills * max(1.0, longer)), given["include_metrics"]))
    return needs


class _Stages:
    """The stage containers this history test runs (replay.seams.run, wrapped): once `stop` is called, as on an
    interrupt of the main thread, running ones are stopped and sealed as interrupted, as replay.entry._stage does
    for its own thread, and no further one starts."""

    def __init__(self, run: Callable):
        self.inner, self.lock, self.stopped = run, threading.Lock(), False
        self.running: set[str | None] = set()

    def run(self, command: list[str], stdout, stderr, timeout: float | None) -> int:
        name = command[command.index("--name") + 1] if "--name" in command else None
        with self.lock:
            if self.stopped:
                raise KeyboardInterrupt
            self.running.add(name)
        try:
            code = self.inner(command, stdout, stderr, timeout)
        finally:
            with self.lock:
                self.running.discard(name)
        if self.stopped:
            raise KeyboardInterrupt
        return code

    def stop(self) -> None:
        with self.lock:
            self.stopped, names = True, list(self.running)
        for name in names:
            if name is not None:
                seams.current.stop(name)


def _span(window: dict) -> dict:
    """A segment window as the nanosecond span registration.inputs.market_inputs takes."""
    return {"start": clock.moment_ns(window["input_start"]), "trade_start": clock.moment_ns(window["trade_start"]),
            "end": clock.moment_ns(window["trade_end"])}


def _export_key(window: dict, selection, lifecycle_bundle: str | None, flags: dict) -> str:
    """The key of a segment's inputs: its window, selection, lifecycle bundle and include_* flags, the arguments of
    registration.inputs.market_inputs besides the market day every segment of a call shares."""
    return json.dumps([_span(window), selection, lifecycle_bundle, flags], sort_keys=True)


def _lifecycle(conn: db.LedgerConnection, recorded: str | None, market_day: str) -> str | None:
    """The lifecycle bundle a segment at `market_day` loads for a run that recorded `recorded`: lifecycle-<market_day>
    when that day is later than the recorded bundle's and its bundle extends the recorded one, directly or through
    the bundles between (it holds every notice the recorded one cites: `market lifecycle` carries the notices of the
    bundle before it forward), so notices recorded after a line's day reach its closing test (#4676, owner
    2026-12-06: "Authorize both"); otherwise the recorded one, which registration.inputs.load_lifecycle refuses at
    another day than its own."""
    later = f"lifecycle-{market_day}"  # dated names sort by date
    if recorded is None or not re.fullmatch(r"lifecycle-\d{4}-\d{2}-\d{2}", recorded) or recorded >= later:
        return recorded
    cited, held = evidence.bundle_digests(conn, recorded), evidence.bundle_digests(conn, later)
    if cited is None or held is None:
        return recorded
    return later if {name for name in cited if notices.FILE.fullmatch(name)} <= held.keys() else recorded


def _planned_key(conn: db.LedgerConnection, item: dict, market_day: str, coverage: dict | None) -> str | None:
    """The export key `item` (of lines.history_plan) will have at `market_day`, read from its research run's coverage
    receipt (the input identity's selection, execution.recorded_inputs' flags, and the lifecycle bundle _lifecycle
    loads for its recorded one); None when it is unreadable (`coverage` None: _coverages), so the segment exports
    alone and refuses as it would have."""
    if coverage is None:
        return None
    try:
        flags = execution.recorded_inputs(coverage)
    except Refusal:
        return None
    selection = flags.pop("selection")
    bundle = _lifecycle(conn, coverage["input_identity"].get("lifecycle_bundle"), market_day)
    return _export_key(item["window"], selection, bundle, flags)


class _Exports:
    """The inputs one history test exports, each once per key (_export_key) and shared by the segments it is
    planned for (`uses`): a segment replays only its window, so participants of one selection, lifecycle bundle and
    flags read the same export (#4552). An export is removed once the last segment planned on it is `done` (or at
    `close`); an export that raises is not kept, so the next segment of its key exports again. A segment whose
    key differs from the planned one (None: unreadable) exports alone."""

    def __init__(self, uses: dict[str, int]):
        self.lock, self.uses = threading.Lock(), dict(uses)
        self.held: dict[str, dict] = {}
        self.locks = {key: threading.Lock() for key in uses}

    def get(self, planned: str | None, key: str, export: Callable[[], dict]) -> tuple[dict, bool]:
        """(the inputs of `key`, whether the caller alone holds them and removes them)."""
        if planned != key or planned is None:
            return export(), True
        with self.locks[key]:
            if key not in self.held:
                self.held[key] = export()
            return self.held[key], False

    def done(self, planned: str | None) -> None:
        if planned is None:
            return
        with self.lock:
            self.uses[planned] -= 1
            last = self.uses[planned] == 0
        if last:
            with self.locks[planned]:
                registration_inputs.cleanup(self.held.pop(planned, None))

    def close(self) -> None:
        for key in list(self.held):
            with self.locks[key]:
                registration_inputs.cleanup(self.held.pop(key, None))


# Failure reasons of a replay that judged the strategy: the audit's findings on its reports, a runtime failure it
# recorded, a runner refusal. A replay that never got that far (a Docker client exiting 125-127, a stage killed for
# memory, reports missing) shows none of them, whatever its outcome reads, and may end otherwise next time.
JUDGED = frozenset({"AUDIT_FINDINGS", "RUNTIME_FAILURE_RECORDED", "RUNNER_REFUSED"})
# Failure reasons of a replay that did not run to its end or whose inputs moved under it (interrupted, a host
# failure, a capture refused for size, inputs changed): what the same inputs, image and configuration may not repeat.
UNSETTLED = frozenset({"EXECUTION_NOT_COMPLETED", "EXECUTION_CAPTURE_LIMIT", "NATIVE_NOT_EXITED", "INPUTS_CHANGED"})


def _corrected(effective):
    """The effective configuration `effective` of a research run as an image with the corrected fill model gives it
    (#5317, owner 2026-12-17): a bars account's DefaultFillModel became MinuteFillModel. Nothing else may differ."""
    account = effective.get("account") if isinstance(effective, dict) else None
    if not isinstance(account, dict) or not account.get("bar_execution") or account.get("fill_model") != "DefaultFillModel":
        return effective
    return {**effective, "account": {**account, "fill_model": "MinuteFillModel"}}


def _unmounted(argv: list[str]) -> list[str]:
    """A research run's container arguments without the two that name an input file: what is left gives its comparable
    configuration, which holds neither file."""
    dropped = {at + offset for at, name in enumerate(argv) if name in ("--universe", "--lifecycle-bundle")
               for offset in (0, 1)}
    return [value for at, value in enumerate(argv) if at not in dropped]


def _moved_image(conn: db.LedgerConnection, record: dict, runtime: str) -> str:
    """The image_ref `runtime` the line's test moves to, or is already on. Everything that could leave a move half
    done is refused before any trial: another image than the one it moved to (HISTORY_IMAGE_FIXED), so no second one is
    tried on segments already read; no replay of the test the defect _corrected names made invalid, so a test that read
    whole is not read again (HISTORY_IMAGE_UNNEEDED); an image that is no build of a commit on main; and one that gives
    any participant, left out for want of economic evidence or not, another configuration than _corrected
    (REPRODUCTION_CONFIG_DIFFERS)."""
    identity = registration_seams.current.resolve_runtime(runtime)
    image, moved = identity["image_ref"], lines.closing_image(conn, record["line_id"])
    if moved is not None:
        if moved != image:
            raise lines.image_fixed(record["name"], image, moved)
        return image
    probes: dict[str, list[str]] = {}
    struck = {row["source_sha256"] for row in lines.history_trials(conn, record["line_id"])
              if row["status"] == "invalid" and any(str(reason.get("locator")).startswith("FILL_ABOVE_BAR_VOLUME:")
                                                    for reason in db.json_column(row["failure_reasons"]) or ())}
    needed = False
    for item in lines.history_participants(conn, record["line_id"]):
        effective = execution.recorded_coverage(conn, item["trial_id"])["effective_config"]
        corrected = _corrected(effective)
        needed |= corrected != effective and item["source_sha256"] in struck
        (argv,), = conn.rows("SELECT runner_argv FROM trial WHERE trial_id = %s", (item["trial_id"],))
        probes.setdefault(trials.comparable_config_sha256(corrected), _unmounted(db.json_column(argv)))
    if not needed:
        raise refuse("HISTORY_IMAGE_UNNEEDED", f"no history run of {record['name']} is invalid for the fill defect a "
                                               "move corrects (FILL_ABOVE_BAR_VOLUME)", missing=(image,))
    for expected, argv in probes.items():
        inspection = registration_seams.current.probe_runtime(identity, argv)
        registration_seams.current.require_main_build(dict(identity), dict(inspection))
        if trials.comparable_config_sha256(inspection["effective_config"]) != expected:
            raise refuse("REPRODUCTION_CONFIG_DIFFERS", f"{image} differs from a candidate's run in more than the "
                                                        "corrected fill model, or lacks it", missing=("effective_config",))
    return image


def _unchanged(item: dict, image: str, replaced: dict | None, export: str, effective) -> dict | None:
    """Why rerunning `item`'s invalid run `replaced` (its export_sha256, image_digest, comparable_config_sha256 and
    failure_reasons) would only repeat it, None when the rerun may differ (#4552, 「都授权」 2026-12-05, narrowing
    20261120-03): that replay ran to its end and judged the strategy (JUDGED) on the export_sha256, image digest and
    comparable configuration (`effective`) the rerun on `image` would have. Replays are deterministic, so only a
    change in one of them, or a run that did not settle (UNSETTLED) or never judged, can make it end otherwise."""
    if replaced is None:
        return None
    reasons = db.json_column(replaced["failure_reasons"]) or []
    found = {"export_sha256": export, "image_digest": db.image_digest(image),
             "comparable_config_sha256": trials.comparable_config_sha256(effective)}
    codes = {reason.get("code") for reason in reasons}
    if codes & UNSETTLED or not codes & JUDGED or any(replaced[key] != value for key, value in found.items()):
        return None
    return {"reason": "RERUN_UNCHANGED", "history_trial_id": item["done"], **found}


def _segment(ledger: db.LedgerProfile, market, market_day: str, line_id: int, item: dict, planned: str | None,
             exports: _Exports, stages: _Stages, memory: int) -> dict:
    """Replay one segment of one candidate's run (`item` of lines.history_plan) as a sealed history trial whose
    stages are limited to `memory` bytes, on the export of its key it shares with the segments `planned` on it. Its lifecycle bundle is the one _lifecycle loads
    at `market_day`; the trial's input identity and runner arguments name that bundle."""
    window = item["window"]
    with db.connect(ledger, "reader") as conn:
        stored = sealed_runs.load_run(conn, item["trial_id"])
        revision = strategies.candidate_by_sha(conn, item["source_sha256"])
        replaced = None if item["done"] is None else conn.one(
            f"SELECT t.export_sha256, {db.TRIAL_IMAGE_DIGEST}, t.comparable_config_sha256, r.failure_reasons "
            "FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.trial_id = %s", (item["done"],))
        recorded, runner_argv, flags = reproduce.stored_runner_argv(
            stored, window["input_start"], window["trade_start"], window["trade_end"])
        bundle = _lifecycle(conn, recorded.get("lifecycle_bundle"), market_day)
    if bundle is not None and bundle != recorded.get("lifecycle_bundle"):
        runner_argv[runner_argv.index("--lifecycle-bundle") + 1] = bundle
    # The segment changes only the window: its image must give the run's configuration otherwise unchanged, or with the
    # one correction a moved test is for.
    effective = (stored["capture"].get("input_coverage") or {}).get("effective_config")
    if item["image"] != stored["trial"]["image_ref"]:
        effective = _corrected(effective)
    selection = dict(recorded["selection"])
    key = _export_key(window, selection, bundle, flags)
    exported, own = None, False
    try:
        exported, own = exports.get(planned, key, lambda: registration_inputs.market_inputs(
            market, market_day, _span(window), dict(selection), bundle, True, ledger, **flags))
        if stages.stopped:
            raise KeyboardInterrupt
        export = exported["identity"]["export_content_sha256"]
        unchanged = _unchanged(item, item["image"], replaced, export, effective)
        if unchanged is not None:
            return {"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
                    "skipped": unchanged}
        sealed = entry.seal(ledger, revision, item["image"], exported, runner_argv, None,
                            history=line_id,
                            comparable_config=trials.comparable_config_sha256(effective), memory=memory)
    finally:
        if own:
            registration_inputs.cleanup(exported)
    found = {"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
             "history_trial_id": sealed["trial_id"], "status": sealed["status"], "replaces": item["done"]}
    if sealed["status"] == "invalid":  # what research history names for the same run
        found["causes"] = report_history.causes(sealed["failure_reasons"])
    return found


def _progress(line: str, began: float) -> None:
    """A progress line of `line history` on stderr, flushed, after the time since `began` (time.monotonic): its JSON
    result alone goes to stdout."""
    print(f"line history: [{_clock(began)}] {line}", file=sys.stderr, flush=True)


def _clock(began: float) -> str:
    """H:MM:SS since `began` (time.monotonic)."""
    return str(timedelta(seconds=round(time.monotonic() - began)))


def _locks(ledger: db.LedgerProfile) -> Path:
    """The directory of the history tests' locks (shared.locks): TRADE_LOCKS when set (compose's mcp, whose ledger
    service directory is mounted read-only and whose every history test runs in its one container), else the ledger
    service's own."""
    return locks.directory(ledger.service_root / "locks")


@contextlib.contextmanager
def _line_lock(ledger: db.LedgerProfile, line_id: int) -> Iterator[None]:
    """Holds the line's history test for this call: a second call on the line while one runs is refused
    (HISTORY_RUNNING), since both would replay the same segments and stop each other's (#5538). An fcntl lock in the
    lock directory (_locks): it holds between the processes of one kernel and goes with the one that held it."""
    with open(_locks(ledger) / f"history-{ledger.database}-{line_id}", "a") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise refuse("HISTORY_RUNNING", f"another line history of line {line_id} of {ledger.name} is running; "
                                            "nothing was started") from None
        yield


class _Reservations:
    """The memory limits of the segments every line history on this host runs (#5662: tests of different lines run
    in separate processes on one Docker engine). Each running segment holds one file, `segment-<token>` in the
    lock directory (_locks), holding its limit and flocked by its holder, so it goes with the process that
    held it; one more lock, `segments`, makes each look and each new file one step. That lock's file keeps what the
    engine had and its containers held when last read with no reservation held (`memory`): read later, the
    containers of running segments, already counted by their limits, would count twice."""

    def __init__(self, ledger: db.LedgerProfile):
        self.folder = _locks(ledger)

    def take(self, need: int, memory: Callable[[], tuple[int, int]]) -> object | None:
        """A held reservation of `need` bytes (release it with `release`) while those held on the host and `need`
        fit in the engine's memory less what its other containers hold and MARGIN, or while none is held; None
        otherwise, and nothing is held."""
        with open(self.folder / "segments", "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            held = self.held()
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
        """The bytes the running segments' reservations hold; a file whose holder ended is removed."""
        held = 0
        for path in self.folder.glob("segment-*"):
            try:
                with open(path) as reserved:
                    try:
                        fcntl.flock(reserved.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    except BlockingIOError:
                        held += int(reserved.read())
                    else:
                        path.unlink(missing_ok=True)
            except FileNotFoundError:  # released while listed
                continue
        return held

    @staticmethod
    def release(handle) -> None:
        with contextlib.closing(handle):
            Path(handle.name).unlink(missing_ok=True)


def _outcome(future: Future) -> str:
    """What an ended segment attempt gave, for its progress line."""
    error = future.exception()
    if error is not None:
        return f"failed ({error.code})" if isinstance(error, Refusal) else f"failed ({type(error).__name__})"
    result = future.result()
    return "skipped" if "skipped" in result else f"{result['status']} as {result['history_trial_id']}"


def _raised(future: Future) -> bool:
    """Whether an ended segment attempt raised what stops the test: anything but a Refusal (run_history)."""
    error = future.exception()
    return error is not None and not isinstance(error, Refusal)


def run_history(ledger: db.LedgerProfile, market, at: str | None, line: str, limit: int | None = None,
                memory: Callable[[], tuple[int, int]] | None = None, runtime: str | None = None) -> dict:
    """Run the segments of `line`'s closing history test that have no history run, then once more those whose
    latest history run is invalid, at most `limit` runs in all, several at once as `memory` (default
    `engine_memory`) has room for their reservations. `runtime` moves the test to that image, or names the one it is
    on (_moved_image). Returns what ran in that order (`replaces`: the invalid history trial a rerun supersedes, else None; an invalid
    run's `causes`, as research history names them), the invalid ones not
    replayed since their rerun could not change (`skipped`, with the reason: _unchanged), the
    segments left without a run (`left`) and with an invalid run not replayed this time (`invalid_left`), and the
    participants left out for want of economic evidence. While the services' upgrade is pending (shared.locks.held in
    the lock directory, #5898) no other segment starts: those running seal, the rest is left, and `paused` says so. A
    segment refused before its run sealed (a Refusal: the participant's image of another contract, another effective configuration, an export refused, killed at the whole
    stage limit) does not stop the others, since each segment's inputs and run are its own: it is reported
    (`refused`, with the refusal's code and message) and counted in `left` or `invalid_left`, as it has no new run,
    and `line history` exits 1 (#5311). Without `at` it runs at the line's own market day (#4549:
    a run bound to a lifecycle bundle replays on that bundle's day, or on a later day whose bundle extends it:
    _lifecycle, #4676). A market day `at` before the line's own is refused
    (HISTORY_MARKET_DAY_EARLY, 20261122-20, user 2026-11-22): its market can end inside the holdout. A segment that raises
    anything else lets those running finish and starts no other; the first such error in that order is raised. A
    call while another runs on the line is refused (HISTORY_RUNNING: _line_lock). In the product image a line keeps
    the image it is on, but nothing runs from an image whose build paired none (RUNTIME_UNPAIRED)."""
    from runtime import pairing
    pairing.require_pair()
    with db.connect(ledger, "reader") as conn:
        record = lines.open_line(conn, line)
    with _line_lock(ledger, record["line_id"]):
        return _run(ledger, market, at, record, limit, memory, runtime)


def _run(ledger: db.LedgerProfile, market, at: str | None, record: dict, limit: int | None,
         memory: Callable[[], tuple[int, int]] | None, runtime: str | None) -> dict:
    """run_history on the open line `record`, holding its lock."""
    source = registration_seams.current.market(market)
    began = time.monotonic()
    # Without `at`, the line's own market day: its pool runs fix lifecycle-<that day>, which a later day loads only
    # when its own bundle extends it (_lifecycle).
    market_day = source.resolve_day(at or str(record["market_day"]))
    first_day, latest = source.days(market_day)
    after_last = latest + timedelta(days=1)
    with db.connect(ledger, "reader") as conn:
        if date.fromisoformat(market_day) < date.fromisoformat(str(record["market_day"])):
            raise refuse("HISTORY_MARKET_DAY_EARLY", f"market day {market_day} is before {record['name']}'s own, "
                                                     f"{record['market_day']}: its market can end inside the holdout",
                         expected=f"{record['market_day']} or later")
        candidates, without = report_history.candidates(conn, record["line_id"])
        covered = registration_seams.coverage(source, market_day)
        image = None if runtime is None else _moved_image(conn, record, runtime)
        plan = lines.history_plan(conn, record["line_id"], first_day, after_last, covered, candidates, image)
        order = {trial_id: _sharpe(conn, trial_id) for trial_id in {item["trial_id"] for item in plan}}
        todo = [item for item in plan if item["window"] is not None
                and (item["done"] is None or item["status"] == "invalid")]
        # The moved segments first: the first of them records the move, and the runs' own controls wait for it.
        todo.sort(key=lambda item: (not item["moved"], item["done"] is not None, order[item["trial_id"]] is None,
                                    -(order[item["trial_id"]] or 0), item["trial_id"]))
        chosen = todo[:limit]
        coverages = _coverages(conn, chosen)
        needs = _needs(conn, chosen, covered["members"], coverages) if chosen else []
        planned = [_planned_key(conn, item, market_day, coverages[item["trial_id"]]) for item in chosen]
    ran = []
    if chosen:
        _progress(f"{record['name']} at {market_day}: {len(chosen)} of {len(todo)} segments to replay", began)
        stages = _Stages(seams.current.run)
        slots: list[Future | None] = [None] * len(chosen)  # each segment's latest attempt
        # Segments to start: in order, but those of one export key together from the first of them, so an export
        # is held while its segments run, not from the first participant's segment to the last one's.
        first = {key: index for index, key in reversed(list(enumerate(planned)))}
        queue = sorted(range(len(chosen)), key=lambda index: (
            index if planned[index] is None else first[planned[index]], index))
        running: dict[Future, int] = {}  # running attempts' segments
        reserved: dict[Future, object] = {}  # their reservations
        reservations, waited = _Reservations(ledger), None  # since when the next segment waits for room on the host
        since: dict[int, float] = {}  # when each segment's latest attempt started
        exports = _Exports(Counter(key for key in planned if key is not None))
        paused = False

        def failed() -> bool:
            return any(slot is not None and slot.done() and _raised(slot) for slot in slots)
        # SIGTERM out through the stop and the exports' removal, as SIGINT goes (entry._terminate_as_interrupt).
        with (entry._terminate_as_interrupt(), contextlib.ExitStack() as cleanup, seams.use(run=stages.run),
              ThreadPoolExecutor(len(chosen), thread_name_prefix="history") as pool):
            cleanup.callback(exports.close)  # after the pool's exit: no segment reads an export any more
            cleanup.callback(lambda: [reservations.release(handle) for handle in reserved.values()])
            try:
                while queue or running:
                    # The services' upgrade is pending (shared.locks.hold, #5898): start no other segment, let those
                    # running seal, and end with the rest left, which the next call replays after the upgrade.
                    if not paused and queue and locks.held(_locks(ledger)):
                        paused = True
                        _progress(f"the services' upgrade is pending: no other segment starts; {len(running)} "
                                  f"running finish, {len(queue)} queued are left for the next call", began)
                    while queue and not failed() and not paused:
                        handle = reservations.take(needs[queue[0]], memory or engine_memory)
                        if handle is None:
                            if waited is None:
                                waited = time.monotonic()
                                _progress(f"{chosen[queue[0]]['label']} of {chosen[queue[0]]['trial_id']} waits for "
                                          f"room in the host's reservations", began)
                            break
                        index, waited = queue.pop(0), None
                        attempt = pool.submit(_segment, ledger, market, market_day, record["line_id"], chosen[index],
                                              planned[index], exports, stages, needs[index])
                        slots[index], running[attempt], since[index] = attempt, index, time.monotonic()
                        reserved[attempt] = handle
                        _progress(f"started {chosen[index]['label']} of {chosen[index]['trial_id']}", began)
                    if not running and (waited is None or failed() or paused):
                        break
                    if running:
                        ended = wait(running, timeout=HEARTBEAT if waited is None else POLL,
                                     return_when=FIRST_COMPLETED).done
                    else:  # wait() returns at once on no futures
                        time.sleep(POLL)
                        ended = set()
                    if not ended and (waited is None or time.monotonic() - waited >= HEARTBEAT):
                        if waited is not None:  # the next line while it still waits, HEARTBEAT later
                            waited = time.monotonic()
                        names = ", ".join(f"{chosen[index]['label']} of {chosen[index]['trial_id']} for "
                                          f"{_clock(since[index])}" for index in running.values())
                        _progress(f"{len(running)} running ({names}), {len(queue)} queued", began)
                    for future in ended:
                        index, error = running.pop(future), future.exception()
                        reservations.release(reserved.pop(future))
                        # Killed at a limit below the stage limit: replayed again at once at the whole limit (the
                        # killed attempt has no run, so a later call would not see it as invalid).
                        if (isinstance(error, Refusal) and error.code == "STAGE_MEMORY_LIMIT"
                                and needs[index] < container.STAGE_MEMORY_BYTES):
                            needs[index], slots[index] = container.STAGE_MEMORY_BYTES, None
                            queue.insert(0, index)
                            outcome = "killed below the stage limit, queued again at the whole limit"
                        else:
                            exports.done(planned[index])
                            outcome = _outcome(future)
                        _progress(f"ended {chosen[index]['label']} of {chosen[index]['trial_id']} after "
                                  f"{_clock(since[index])}: {outcome} ({len(running)} running, {len(queue)} queued)", began)
            except BaseException:
                stages.stop()  # the pool's exit then waits for the running segments to seal as interrupted
                raise
        started = [(item, slot) for item, slot in zip(chosen, slots, strict=True) if slot is not None]
        for _, future in started:
            if _raised(future):
                raise future.exception()  # type: ignore[misc]
        ran = [future.result() for _, future in started if future.exception() is None]
        refused = [{"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
                    "code": error.code, "message": error.message}
                   for item, future in started if isinstance(error := future.exception(), Refusal)]
        rest = [item for item, slot in zip(chosen, slots, strict=True) if slot is None or slot.exception() is not None
                ] + todo[len(chosen):]
    else:
        rest, refused, paused = todo, [], False
    return {"paused": paused, "line": record["name"], "market_day": market_day,
            "ran": [item for item in ran if "skipped" not in item],
            "skipped": [item for item in ran if "skipped" in item], "refused": refused,
            "left": sum(item["done"] is None for item in rest),
            "invalid_left": sum(item["done"] is not None for item in rest),
            "participants": len({item["source_sha256"] for item in plan}), "without_economic_evidence": without,
            "segments_without_trading": sum(item["window"] is None for item in plan)}


def running_trials(ledger: db.LedgerProfile) -> set[int] | None:
    """The trials of `ledger` with a running stage container (replay.entry.container_name), None when Docker does not
    answer."""
    try:
        names = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True,
                               check=True, timeout=60).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return None
    prefix = entry.container_name(ledger, 0, "stage").removesuffix("0-stage")
    return {int(found.group(1)) for name in names
            if name.startswith(prefix) and (found := re.fullmatch(r"(\d+)-\w+", name[len(prefix):]))}


def progress(ledger: db.LedgerProfile, market, line: str) -> dict:
    """How far `line`'s closing history test got, from any process at any time, read from the ledger and the running
    replay containers alone (stored nothing): its segments at the line's own market day as `line close` requires
    them (`total`), those whose latest history run passed or is invalid (`line close` takes both; the next `line
    history` replays an invalid one once more unless that would repeat it), those `running` now (lines.history_plan's
    `attempt` whose stage container runs, with its seconds since the trial opened), those `left` without a run (of
    them, `interrupted`: an attempt no container runs, lost to an interrupt, a restart or a kill, which the next
    call replays), the mean seconds a passed history run of the line took from its trial's opening to its seal, the
    work left at that mean for the segments left and those running and, while segments run, an `estimated_finish`
    with that work shared by as many at once as run now. `running` is None, and nothing is estimated, when Docker
    does not answer."""
    with db.connect(ledger, "reader") as conn:
        record = lines.open_line(conn, line)
        days = report_history.market_days(market, str(record["market_day"]))
        plan = [item for item in lines.history_plan(conn, record["line_id"], *days,
                                                     report_history.qualified(conn, record["line_id"]))
                if item["window"] is not None]
        sealed = [row for row in lines.history_trials(conn, record["line_id"]) if row["status"] == "passed"]
        (now,), = conn.rows("SELECT UTC_TIMESTAMP(6)")
    containers = running_trials(ledger)
    running, interrupted, passed, invalid, left = [], 0, 0, 0, 0
    for item in plan:
        attempt = item["attempt"]
        if attempt is not None and containers is not None and attempt["trial_id"] in containers:
            running.append({"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
                            "history_trial_id": attempt["trial_id"],
                            "seconds": round((now - attempt["opened"]).total_seconds())})
        elif item["done"] is not None:
            passed += item["status"] == "passed"
            invalid += item["status"] == "invalid"
        else:
            left += 1
            interrupted += attempt is not None and containers is not None
    durations = [(row["sealed"] - row["opened"]).total_seconds() for row in sealed]
    mean = round(sum(durations) / len(durations)) if durations else None
    work = None if mean is None or containers is None else (
        left * mean + sum(max(0, mean - item["seconds"]) for item in running))
    finish = None if work is None or not running else (now + timedelta(seconds=work / len(running))).isoformat(
        timespec="seconds") + "Z"
    name = record["name"]
    if containers is None:
        steps = ["Docker does not answer, so what runs is unknown: ask again once it does."]
    elif running:
        steps = [f"The test runs: ask `line progress --line {name}` again later; never start a second one."]
    elif left:
        steps = [f"No segment runs: `line history --line {name}` resumes from the {left} segments left."]
    else:
        steps = [f"Every segment has a history run: read `research history --line {name} --holdout`, then "
                 f"`line close --line {name}`."]
        if invalid:
            steps.append(f"`line history --line {name}` would replay the {invalid} invalid ones once more, skipping "
                         "those a rerun would only repeat.")
    return {"line": name, "market_day": str(record["market_day"]), "total": len(plan), "passed": passed,
            "invalid": invalid, "running": None if containers is None else running, "left": left,
            "interrupted": interrupted, "mean_segment_seconds": mean, "sealed_runs": len(durations),
            "work_left_seconds": None if work is None else round(work), "estimated_finish": finish,
            "next_actions": steps}
