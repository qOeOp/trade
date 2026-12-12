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
A segment whose inputs two sources' runs failed on (_Holds: the same export and the same audit finding the inputs
made, _signatures) is
held for the other participants: not replayed, and reported with that reason (`held`) until a rerun on another
export or one that passes lifts it. A past window's export is hashed from its content alone, so a later market
day exports it again unchanged; when both runs of the pair could only be skipped (their export, image and
configuration are their reruns'), the hold is final (final_holds) and `line close` accepts the held segment as it
accepts an invalid run (#5297, the user 2026-12-12: 「暂缓段可终结 (推荐)」); any other held segment still refuses it.

Segments replay several at once, as many as Docker's memory has room for: each segment's stages are limited to its
`reservation`, a bound derived from its participant's research run and the stage memory measured on such replays
(docs/plans/history-width-20261205.zh.md), never more than runtime.container.STAGE_MEMORY_BYTES; a replay's stages
run one after another, so a segment starts while the limits of those running and its own fit in the Docker
engine's memory, less what its running containers held when the test began and `MARGIN`, and the first always
starts. A segment killed at a limit below the stage limit (STAGE_MEMORY_LIMIT) is replayed again at once at the
whole stage limit. The segments of one window, selection, lifecycle bundle and flags share one export into a fresh
directory, exported by the first of them to start and removed once the last has sealed (#4552: participants replay
one segment over the same inputs; their mounts are read-only), and each seals through replay.entry.seal, whose
ledger writes rerun on a concurrent commit; the segments start in the order above, those of one export together from the first of them, and what ran is returned in
that order whatever finished first.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
import contextlib
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import date, timedelta
import json
import math
import re
import subprocess
import sys
from pathlib import Path
import threading

from ledger import db, evidence, execution, lines, metrics, strategies, trials
from market import lifecycle, notices
from registration import inputs as registration_inputs, seams as registration_seams
from replay import entry, reproduce, seams
from report import history as report_history, measures
from runtime import container
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


# Docker's own memory beside its containers' (the engine, the VM kernel on Docker Desktop), kept free of replays.
MARGIN = 2**30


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


def reservation(contracts: int, contract_months: int, fills: int) -> int:
    """The memory limit of a bars replay's stages with `contracts` contracts, `contract_months` months of them in its
    window and `fills` fills: HEADROOM times the measured bound, at most runtime.container.STAGE_MEMORY_BYTES."""
    return min(container.STAGE_MEMORY_BYTES, HEADROOM * container.stage_peak(contracts, contract_months, fills))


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
    contracts in each month, or the pool's members of each month its window touches) and the fills its research run
    sealed, scaled up to a longer window, never down
    (a segment may trade more often than the run did on average). A quote or trade replay, which no measurement
    covers, a run whose fills or inputs are unreadable, and a segment replayed again after an invalid run (which may
    have been killed at its limit) get the whole stage memory limit. `coverages` are the runs' receipts
    (_coverages)."""
    runs = metrics.load_runs(conn, {item["trial_id"] for item in items}, series=False, listing=True)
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
                                 math.ceil(fills * max(1.0, longer))))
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


# Audit findings (engine.audit.FINDINGS) the inputs make whatever a strategy does: bars ending without a termination,
# lifecycle receipts, counts or events that do not reconcile.
INPUT_FINDINGS = frozenset({
    "DATA_ENDS_WITHOUT_TERMINATION", "LIFECYCLE_COVERAGE_MISSING", "LIFECYCLE_COVERAGE_MISMATCH",
    "LIFECYCLE_BUNDLE_MISSING", "LIFECYCLE_COUNT_MISMATCH", "LIFECYCLE_EVENT_INVALID", "LIFECYCLE_DUPLICATE_EVENT"})
# Findings of a position or order a strategy left open at a termination, or an order after one: the inputs' only when
# no notice announced it, so the export derived it from where the data ends (_derived); before a noticed one the
# strategy should have left.
TERMINATION_FINDINGS = frozenset({"POSITION_OPEN_AT_TERMINATION", "ORDER_OPEN_AT_TERMINATION", "LATE_ORDER_EVENT"})
# The findings whose detail starts with the contract they are about.
NAMES_CONTRACT = TERMINATION_FINDINGS | {"DATA_ENDS_WITHOUT_TERMINATION"}


def _signatures(reasons) -> set[tuple[str, str | None]]:
    """(finding code, contract or None) of each audit finding among a run's failure reasons the inputs may have made:
    INPUT_FINDINGS and TERMINATION_FINDINGS, the latter the inputs' only on a contract _derived holds. The sealed
    finding is "<code>: <detail>" (engine.audit.finding), its detail starting with the contract for NAMES_CONTRACT."""
    found = set()
    for item in reasons or ():
        locator = item.get("locator") if isinstance(item, dict) and item.get("code") == "AUDIT_FINDINGS" else None
        if isinstance(locator, str) and ": " in locator:
            code, detail = locator.split(": ", 1)
            if code in INPUT_FINDINGS or code in TERMINATION_FINDINGS:
                found.add((code, (detail.split() or [""])[0].rstrip(":") if code in NAMES_CONTRACT else None))
    return found


def _derived(exported: dict) -> frozenset[str]:
    """The contracts of an export (registration.inputs.market_inputs) whose termination no notice announced: a piece
    whose lifecycle episode cites no source (market.derived_episode) and ends. Read from the export's receipts, which
    its export_sha256 covers (registration.inputs.export_fingerprint), not from the audit's words, which runtimes
    before #4569 do not write (#4666)."""
    found = set()
    for symbol in exported["symbols"]:
        receipt = json.loads((Path(exported["root"]) / symbol / registration_inputs.RECEIPT).read_text(encoding="utf-8"))
        for piece in receipt.get("pieces") or ():
            episode = piece.get("episode") if isinstance(piece, dict) else None
            if (isinstance(episode, dict) and episode.get("sources") == []
                    and lifecycle.termination(episode) is not None):
                found.add(str(piece.get("instrument_id")))
    return frozenset(found)


class _Holds:
    """What the line's history runs show of each export (#4552, 「都授权」 2026-12-05): a segment's export holds
    when the latest history runs of two sources on it (the same export_sha256) are invalid on the same finding the
    inputs made (_signatures, a termination finding only on a contract the export derived: _derived) of the same
    contract; a participant with no failing run there is then held on it, not replayed, since
    its run would meet the inputs every participant shares. A source's later run on the export replaces what its
    earlier one showed, so a rerun that passes there lifts the hold, and an export of other content is never held
    by this one. Another market day does not change a past window's export (its identity is its content), so a
    hold lifts there only if the content does (final_holds: the hold nothing can lift)."""

    def __init__(self, rows: list[dict]):
        self.lock = threading.Lock()
        self.seen: dict[str, dict[str, tuple[int, set]]] = {}  # export -> source -> (trial, signatures)
        for row in rows:  # in trial order: the latest run of a source on an export is the last
            if row["status"] is not None:
                self.record(row["export_sha256"], row["source_sha256"], row["trial_id"],
                            _signatures(db.json_column(row["failure_reasons"])) if row["status"] == "invalid" else set())

    def record(self, export: str, source: str, trial_id: int, signatures: set) -> None:
        with self.lock:
            self.seen.setdefault(export, {})[source] = (trial_id, signatures)

    def held(self, export: str, source: str, derived: frozenset[str]) -> dict | None:
        """Why `source` is held on `export`, whose derived terminations are `derived` (_derived), None when it is not."""
        with self.lock:
            runs = {other: (trial_id, {(code, contract) for code, contract in signatures
                                       if code not in TERMINATION_FINDINGS or contract in derived})
                    for other, (trial_id, signatures) in self.seen.get(export, {}).items()}
        if source in runs and runs[source][1]:
            return None  # its own run failed there: it reruns (or not) as any invalid segment does
        found: dict[tuple, dict[str, int]] = {}
        for other, (trial_id, signatures) in runs.items():
            for signature in signatures:
                found.setdefault(signature, {})[other] = trial_id
        shared = sorted((signature, by) for signature, by in found.items() if len(by) >= 2)
        if not shared:
            return None
        (code, contract), by = shared[0]
        return {"reason": "SHARED_INPUT_FAILURE", "export_sha256": export, "finding": code, "contract": contract,
                "history_trial_ids": sorted(by.values())}


# Failure reasons of a replay that judged the strategy: the audit's findings on its reports, a runtime failure it
# recorded, a runner refusal. A replay that never got that far (a Docker client exiting 125-127, a stage killed for
# memory, reports missing) shows none of them, whatever its outcome reads, and may end otherwise next time.
JUDGED = frozenset({"AUDIT_FINDINGS", "RUNTIME_FAILURE_RECORDED", "RUNNER_REFUSED"})
# Failure reasons of a replay that did not run to its end or whose inputs moved under it (interrupted, a host
# failure, a capture refused for size, inputs changed): what the same inputs, image and configuration may not repeat.
UNSETTLED = frozenset({"EXECUTION_NOT_COMPLETED", "EXECUTION_CAPTURE_LIMIT", "NATIVE_NOT_EXITED", "INPUTS_CHANGED"})


def _unchanged(item: dict, stored: dict, replaced: dict | None, export: str, effective) -> dict | None:
    """Why rerunning `item`'s invalid run `replaced` (its export_sha256, image_digest, comparable_config_sha256 and
    failure_reasons) would only repeat it, None when the rerun may differ (#4552, 「都授权」 2026-12-05, narrowing
    20261120-03): that replay ran to its end and judged the strategy (JUDGED) on the export_sha256, image digest and
    comparable configuration the rerun of `stored` (the research run) would have. Replays are deterministic, so only a
    change in one of them, or a run that did not settle (UNSETTLED) or never judged, can make it end otherwise."""
    if replaced is None:
        return None
    reasons = db.json_column(replaced["failure_reasons"]) or []
    found = {"export_sha256": export, "image_digest": str(stored["trial"]["image_ref"]).rsplit("@", 1)[-1],
             "comparable_config_sha256": trials.comparable_config_sha256(effective)}
    codes = {reason.get("code") for reason in reasons}
    if codes & UNSETTLED or not codes & JUDGED or any(replaced[key] != value for key, value in found.items()):
        return None
    return {"reason": "RERUN_UNCHANGED", "history_trial_id": item["done"], **found}


def _prepare(ledger: db.LedgerProfile, market_day: str, item: dict) -> dict:
    """What replaying `item` (of lines.history_plan) at `market_day` takes: its research run (`stored`), source
    revision, the invalid run its rerun replaces (`replaced`), runner arguments, the effective configuration, the
    selection, lifecycle bundle (_lifecycle) and flags of its export and that export's key (_export_key)."""
    window = item["window"]
    with db.connect(ledger, "reader") as conn:
        stored = metrics.load_run(conn, item["trial_id"])
        revision = strategies.candidate_by_sha(conn, item["source_sha256"])
        replaced = None if item["done"] is None else conn.one(
            f"SELECT t.export_sha256, {db.TRIAL_IMAGE_DIGEST}, t.comparable_config_sha256, r.failure_reasons "
            "FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.trial_id = %s", (item["done"],))
        recorded, runner_argv, flags = reproduce.stored_runner_argv(
            stored, window["input_start"], window["trade_start"], window["trade_end"])
        bundle = _lifecycle(conn, recorded.get("lifecycle_bundle"), market_day)
    if bundle is not None and bundle != recorded.get("lifecycle_bundle"):
        runner_argv[runner_argv.index("--lifecycle-bundle") + 1] = bundle
    # The segment changes only the window: the image must give the run's configuration otherwise unchanged.
    effective = (stored["capture"].get("input_coverage") or {}).get("effective_config")
    selection = dict(recorded["selection"])
    return {"stored": stored, "revision": revision, "replaced": replaced, "runner_argv": runner_argv,
            "effective": effective, "selection": selection, "bundle": bundle, "flags": flags,
            "key": _export_key(window, selection, bundle, flags)}


def _export(ledger: db.LedgerProfile, market, market_day: str, item: dict, ready: dict) -> Callable[[], dict]:
    """The export of `item`, prepared as `ready` (_prepare), as registration.inputs.market_inputs gives it."""
    return lambda: registration_inputs.market_inputs(market, market_day, _span(item["window"]), dict(ready["selection"]),
                                                     ready["bundle"], True, ledger, **ready["flags"])


def _segment(ledger: db.LedgerProfile, market, market_day: str, line_id: int, item: dict, planned: str | None,
             exports: _Exports, holds: _Holds, stages: _Stages, memory: int) -> dict:
    """Replay one segment of one candidate's run (`item` of lines.history_plan) as a sealed history trial whose
    stages are limited to `memory` bytes, on the export of its key it shares with the segments `planned` on it,
    unless `holds` holds it on that export (then `held` gives why). Its lifecycle bundle is the one _lifecycle loads
    at `market_day`; the trial's input identity and runner arguments name that bundle."""
    ready = _prepare(ledger, market_day, item)
    stored = ready["stored"]
    exported, own = None, False
    try:
        exported, own = exports.get(planned, ready["key"], _export(ledger, market, market_day, item, ready))
        if stages.stopped:
            raise KeyboardInterrupt
        export = exported["identity"]["export_content_sha256"]
        held = holds.held(export, item["source_sha256"], _derived(exported))
        if held is not None:
            return {"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
                    "held": held}
        unchanged = _unchanged(item, stored, ready["replaced"], export, ready["effective"])
        if unchanged is not None:
            return {"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
                    "skipped": unchanged}
        sealed = entry.seal(ledger, ready["revision"], stored["trial"]["image_ref"], exported, ready["runner_argv"],
                            None, history=line_id,
                            comparable_config=trials.comparable_config_sha256(ready["effective"]), memory=memory)
    finally:
        if own:
            registration_inputs.cleanup(exported)
    holds.record(export, item["source_sha256"], sealed["trial_id"],
                 _signatures(sealed["failure_reasons"]) if sealed["status"] == "invalid" else set())
    return {"source_sha256": item["source_sha256"], "segment": item["label"], "run": item["trial_id"],
            "history_trial_id": sealed["trial_id"], "status": sealed["status"], "replaces": item["done"]}


def final_holds(ledger: db.LedgerProfile, market, conn: db.LedgerConnection, record: dict, plan: list[dict],
                left: list[dict]) -> list[dict]:
    """The segments of `left` (items of `plan`, lines.history_plan at the line `record`'s own market day, without a
    history run) held for good (#5297, the user 2026-12-12: 「暂缓段可终结 (推荐)」): `line history` holds each on its
    export at that day (_Holds), and each run of the pair holding it is the latest of its own segment and would
    only be skipped there (_unchanged: it ran to its end, judged the strategy, and its export, image and
    configuration are those its rerun would have). Nothing can then lift the hold, so `line close` accepts the
    segment as it accepts an invalid run. Only a segment some participant's latest run failed on can be held, so
    no other is exported; each export is made once and removed before this returns."""
    line_id = record["line_id"]
    market_day = registration_seams.current.market(market).resolve_day(str(record["market_day"]))
    failed = {item["label"] for item in plan if item["status"] == "invalid"}
    holds = _Holds(conn.dicts(
        "SELECT t.trial_id, t.source_sha256, t.export_sha256, r.status, r.failure_reasons FROM trial t "
        "LEFT JOIN run r ON r.trial_id = t.trial_id WHERE t.purpose = 'history' AND t.line_id = %s "
        "ORDER BY t.trial_id", (line_id,)))
    by_run = {item["done"]: item for item in plan if item["done"] is not None and item["window"] is not None}
    made: dict[str, dict] = {}

    def exported(item: dict) -> tuple[dict, dict]:
        ready = _prepare(ledger, market_day, item)
        if ready["key"] not in made:
            made[ready["key"]] = _export(ledger, market, market_day, item, ready)()
        return ready, made[ready["key"]]

    def settled(item: dict) -> bool:
        ready, inputs = exported(item)
        return _unchanged(item, ready["stored"], ready["replaced"], inputs["identity"]["export_content_sha256"],
                          ready["effective"]) is not None

    final = []
    try:
        for item in (item for item in left if item["label"] in failed):
            inputs = exported(item)[1]
            held = holds.held(inputs["identity"]["export_content_sha256"], item["source_sha256"], _derived(inputs))
            if held is None:
                continue
            pair = [by_run.get(trial_id) for trial_id in held["history_trial_ids"]]
            if all(other is not None and settled(other) for other in pair):
                final.append({"source_sha256": item["source_sha256"], "segment": item["label"], "held": held})
    finally:
        for inputs in made.values():
            registration_inputs.cleanup(inputs)
    return final


def _progress(line: str) -> None:
    """A progress line of `line history` on stderr, flushed: its JSON result alone goes to stdout."""
    print(f"line history: {line}", file=sys.stderr, flush=True)


def _outcome(future: Future) -> str:
    """What an ended segment attempt gave, for its progress line."""
    error = future.exception()
    if error is not None:
        return f"failed ({error.code})" if isinstance(error, Refusal) else f"failed ({type(error).__name__})"
    result = future.result()
    return ("held" if "held" in result else "skipped" if "skipped" in result
            else f"{result['status']} as {result['history_trial_id']}")


def run_history(ledger: db.LedgerProfile, market, at: str | None, line: str, limit: int | None = None,
                memory: Callable[[], tuple[int, int]] | None = None) -> dict:
    """Run the segments of `line`'s closing history test that have no history run, then once more those whose
    latest history run is invalid, at most `limit` runs in all, several at once as `memory` (default
    `engine_memory`) has room for their reservations; returns what ran in that order (`replaces`: the invalid history trial a rerun supersedes, else None), the
    segments held on inputs two sources' runs failed on (`held`, with the reason: _Holds), the invalid ones not
    replayed since their rerun could not change (`skipped`, with the reason: _unchanged), the
    segments left without a run (`left`) and with an invalid run not replayed this time (`invalid_left`), and the
    participants left out for want of economic evidence. Without `at` it runs at the line's own market day (#4549:
    a run bound to a lifecycle bundle replays on that bundle's day, or on a later day whose bundle extends it:
    _lifecycle, #4676). A market day `at` before the line's own is refused
    (HISTORY_MARKET_DAY_EARLY, 20261122-20, user 2026-11-22): its market can end inside the holdout. A segment that raises lets those running finish and starts
    no other; the first such error in that order is raised."""
    source = registration_seams.current.market(market)
    with db.connect(ledger, "reader") as conn:
        record = lines.open_line(conn, line)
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
        plan = lines.history_plan(conn, record["line_id"], first_day, after_last, covered, candidates)
        order = {trial_id: _sharpe(conn, trial_id) for trial_id in {item["trial_id"] for item in plan}}
        todo = [item for item in plan if item["window"] is not None
                and (item["done"] is None or item["status"] == "invalid")]
        todo.sort(key=lambda item: (item["done"] is not None, order[item["trial_id"]] is None,
                                    -(order[item["trial_id"]] or 0), item["trial_id"]))
        chosen = todo[:limit]
        coverages = _coverages(conn, chosen)
        needs = _needs(conn, chosen, covered["members"], coverages) if chosen else []
        planned = [_planned_key(conn, item, market_day, coverages[item["trial_id"]]) for item in chosen]
        holds = _Holds(conn.dicts(
            "SELECT t.trial_id, t.source_sha256, t.export_sha256, r.status, r.failure_reasons FROM trial t "
            "LEFT JOIN run r ON r.trial_id = t.trial_id WHERE t.purpose = 'history' AND t.line_id = %s "
            "ORDER BY t.trial_id", (record["line_id"],)))
    ran = []
    if chosen:
        _progress(f"{record['name']} at {market_day}: {len(chosen)} of {len(todo)} segments to replay")
        total, held = (memory or engine_memory)()
        room, stages = total - held - MARGIN, _Stages(seams.current.run)
        slots: list[Future | None] = [None] * len(chosen)  # each segment's latest attempt
        # Segments to start: in order, but those of one export key together from the first of them, so an export
        # is held while its segments run, not from the first participant's segment to the last one's.
        first = {key: index for index, key in reversed(list(enumerate(planned)))}
        queue = sorted(range(len(chosen)), key=lambda index: (
            index if planned[index] is None else first[planned[index]], index))
        running: dict[Future, int] = {}  # running attempts' segments
        exports = _Exports(Counter(key for key in planned if key is not None))

        def failed() -> bool:
            return any(slot is not None and slot.done() and slot.exception() is not None for slot in slots)
        # SIGTERM out through the stop and the exports' removal, as SIGINT goes (entry._terminate_as_interrupt).
        with (entry._terminate_as_interrupt(), contextlib.ExitStack() as cleanup, seams.use(run=stages.run),
              ThreadPoolExecutor(len(chosen), thread_name_prefix="history") as pool):
            cleanup.callback(exports.close)  # after the pool's exit: no segment reads an export any more
            try:
                while queue or running:
                    while (queue and not failed() and (
                            not running or sum(needs[index] for index in running.values()) + needs[queue[0]] <= room)):
                        index = queue.pop(0)
                        attempt = pool.submit(_segment, ledger, market, market_day, record["line_id"], chosen[index],
                                              planned[index], exports, holds, stages, needs[index])
                        slots[index], running[attempt] = attempt, index
                        _progress(f"started {chosen[index]['label']} of {chosen[index]['trial_id']}")
                    if not running:
                        break
                    for future in wait(running, return_when=FIRST_COMPLETED).done:
                        index, error = running.pop(future), future.exception()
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
                        _progress(f"ended {chosen[index]['label']} of {chosen[index]['trial_id']}: {outcome} "
                                  f"({len(running)} running, {len(queue)} queued)")
            except BaseException:
                stages.stop()  # the pool's exit then waits for the running segments to seal as interrupted
                raise
        started = [slot for slot in slots if slot is not None]
        for future in started:
            failure = future.exception()
            if failure is not None:
                raise failure
        ran = [future.result() for future in started]
        rest = [item for item, slot in zip(chosen, slots, strict=True) if slot is None] + todo[len(chosen):]
    else:
        rest = todo
    return {"line": record["name"], "market_day": market_day,
            "ran": [item for item in ran if "held" not in item and "skipped" not in item],
            "held": [item for item in ran if "held" in item], "skipped": [item for item in ran if "skipped" in item],
            "left": sum(item["done"] is None for item in rest),
            "invalid_left": sum(item["done"] is not None for item in rest),
            "participants": len({item["source_sha256"] for item in plan}), "without_economic_evidence": without,
            "segments_without_trading": sum(item["window"] is None for item in plan)}
