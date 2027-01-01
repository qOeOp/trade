"""Which trials count as tests, a line's multiple-testing reading and a run's deflated Sharpe range."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import math
import statistics

from deploy import generation
from ledger import db, evidence, lines, problems, publish
from registration import availability, precheck, reproduction
from report import candidates as report_candidates, closing_rule, correlation, measures
from shared import clock
from shared.refusals import refuse


def failure_receipts(data: bytes) -> list[dict] | None:
    """The runtime failure receipts in receipt bytes; None when a line is no structured receipt."""
    receipts = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            return None
        if not isinstance(item, dict) or not isinstance(item.get("stage"), str):
            return None
        receipts.append(item)
    return receipts


def stopped_before_strategy(capture: Mapping | None, failures: bytes | None) -> bool:
    """Whether a sealed capture (execution.read_capture's `stages`, `outcome` and `statuses`) shows the runner
    stopped before any strategy result existed: the replay completed on the host, the native runner exited
    nonzero without writing its summary, and every runtime failure it recorded (if any) ended the run before
    market data reached a strategy (problems.before_strategy)."""
    if not isinstance(capture, Mapping):
        return False
    statuses = capture.get("statuses")
    if not isinstance(statuses, Mapping):
        statuses = {}
    recorded = capture.get("stages")
    native = recorded.get("native") if isinstance(recorded, Mapping) else None
    exited = (isinstance(native, Mapping) and native.get("state") == "exited" and isinstance(native.get("exit_code"), int)
              and native["exit_code"] != 0)
    if (not exited or (capture.get("outcome") or {}).get("kind") != "completed"
            or statuses.get(problems.SUMMARY) in ("captured", "hashed")):
        return False
    receipts = failure_receipts(failures) if failures else []
    return receipts is not None and all(problems.before_strategy(item) for item in receipts)


def _stopped(conn: db.LedgerConnection) -> set[int]:
    """The trials stopped_before_strategy holds, from the trial_capture and trial_file rows and only the runtime
    failure receipts of the captures that can qualify, each hash checked; an unreadable receipt counts the trial."""
    found: dict[int, dict] = {}
    for row in conn.dicts("SELECT c.trial_id, c.native_state, c.native_exit_code, c.outcome_kind, s.status AS summary, "
                          "f.status AS failures FROM trial_capture c LEFT JOIN trial_file s ON s.trial_id = c.trial_id "
                          "AND s.path = %s LEFT JOIN trial_file f ON f.trial_id = c.trial_id AND f.path = %s "
                          "WHERE c.outcome_kind = 'completed' AND c.native_state = 'exited' AND c.native_exit_code <> 0",
                          (problems.SUMMARY, problems.RUNTIME_ERRORS)):
        found[row["trial_id"]] = row
    receipts: dict[int, bytes | None] = {}
    named = [f"trial-{trial_id}-capture" for trial_id, row in found.items() if row["failures"] == "captured"]
    for bundle, content, stored in conn.rows_in(f"SELECT e.bundle, c.content, e.sha256 FROM {evidence.FILES_FROM} "
                                                "WHERE e.bundle IN () AND e.path = %s", named,
                                                after=(problems.RUNTIME_ERRORS,)):
        content = bytes(content)
        receipts[int(bundle.split("-")[1])] = content if hashlib.sha256(content).hexdigest() == stored else None
    stopped = set()
    for trial_id, row in found.items():
        capture = {"stages": {"native": {"state": row["native_state"], "exit_code": row["native_exit_code"]}},
                   "outcome": {"kind": row["outcome_kind"]}, "statuses": {problems.SUMMARY: row["summary"]}}
        failures = None
        if row["failures"] == "captured":
            failures = receipts.get(trial_id)
            if failures is None:
                continue  # unreadable receipts: the trial counts
        if stopped_before_strategy(capture, failures):
            stopped.add(trial_id)
    return stopped


def counted_trials(conn: db.LedgerConnection, matches: Callable[[int, int], bool] | None = None) -> dict:
    """The trials that count as tests of a strategy, and the ones that do not (user decision
    2026-10-20): a reproduction (an explore trial replaying an earlier trial that has a run, with the
    same source, image digest, windows, instruments, export content and comparable configuration, or one
    reproduction.matches; a history trial with all of those of an earlier counted history trial, the rerun of an
    invalid segment by `line history`, which looks at nothing its first trial did not)
    and a trial the product stopped before the strategy ran (stopped_before_strategy). Derived from the
    stored trial, instrument and capture rows; nothing is marked. Each counted trial carries its
    `instruments` (a list of instrument IDs). `matches` is the reading's reproduction.matcher, when it has one."""
    trials = conn.dicts(f"SELECT t.trial_id, t.purpose, t.source_sha256, {db.TRIAL_IMAGE_DIGEST}, t.export_sha256, "
                        "t.comparable_config_sha256, t.input_start, t.trade_start, t.trade_end, r.status FROM trial t LEFT JOIN run r "
                        "ON r.trial_id = t.trial_id ORDER BY t.trial_id")
    instruments: dict[int, list[str]] = {}
    for trial_id, symbol in conn.rows("SELECT trial_id, symbol FROM trial_instrument "
                                      "ORDER BY trial_id, symbol"):
        instruments.setdefault(trial_id, []).append(symbol)
    stopped_ids = _stopped(conn)
    matches = matches or reproduction.matcher(conn)
    # Earlier trials by identity, filled in trial-ID order, so each trial looks only at its own bucket.
    with_run: set[tuple] = set()
    history: set[tuple] = set()
    by_source: dict[tuple, list[int]] = {}
    reproductions, stopped, counted = [], [], []
    for trial in trials:
        trial_id = trial["trial_id"]
        trial["instruments"] = instruments.get(trial_id, [])
        identity = (trial["source_sha256"], trial["image_digest"], tuple(trial["instruments"]), trial["input_start"],
                    trial["trade_start"], trial["trade_end"])
        source = (identity[0], *identity[2:])
        # CF-09: an explore that changes only the configuration (--leverage, --starting-balance) is a new test.
        exact = (*identity, trial["export_sha256"], trial["comparable_config_sha256"])
        reproduced = (trial["purpose"] == "explore" and (
            exact in with_run
            or any(matches(trial_id, earlier) for earlier in by_source.get(source, ())))
            or trial["purpose"] == "history" and exact in history)
        by_source.setdefault(source, []).append(trial_id)
        if trial["status"] is not None:
            with_run.add(exact)
        if reproduced:
            reproductions.append(trial_id)
        elif trial_id in stopped_ids:
            stopped.append(trial_id)
        else:
            counted.append(trial)
            if trial["purpose"] == "history":
                history.add(exact)
    return {"counted": counted, "reproductions": reproductions, "stopped_before_strategy": stopped}


@contextmanager
def judged_at(conn: db.LedgerConnection, line: str | int) -> Iterator[db.LedgerConnection]:
    """The connection the trials `line` is judged on are read on: `conn` while the line is open, one pinned on the commit
    that closed it (lines.closing_commit) once closed, so nothing recorded later moves its bars either way (#6585). Its
    own candidates' evidence is judged on `conn`, so a source review that fails later still refuses its candidate."""
    closing = lines.closing_commit(conn, line)
    if closing is None:
        yield conn
        return
    with db.read_as_of(conn.profile, closing) as then:
        yield then


def judged(conn: db.LedgerConnection, line: str | int, counted: list[dict] | None,
           assess: Callable[[list[int]], Mapping[int, Mapping]] | None
           ) -> tuple[list[dict], dict | None]:
    """(the counted trials, multiple_testing) `line` is judged on: from `counted` (None: read here)
    and `assess`, read on `conn`, while it is open; once closed both as its closing commit holds them, with the evidence
    the runs had there (judged_at). Without `assess` multiple_testing is not read: None."""
    with judged_at(conn, line) as then:
        if counted is None or then is not conn:
            counted = counted_trials(then)["counted"]
        if assess is None:
            return counted, None
        if then is not conn:
            assess = report_candidates.assessor(then, availability.check_identity(), precheck.review_records(then))
        return counted, multiple_testing(then, line, counted, assess)


def _contracts(value) -> set[str]:
    """The Binance symbols of a counted trial (counted_trials' `instruments`, from input_identity.symbols)."""
    return {item for item in value if isinstance(item, str)} if isinstance(value, (list, tuple)) else set()


def overlapping_trials(trials: Iterable[Mapping], instruments: set[str], start: datetime, end: datetime) -> list:
    """The trials that traded one of `instruments` in a trading window overlapping [start, end): of
    every purpose, market day and line, since each looked at the same contract and period."""
    return [trial for trial in trials if trial["trade_start"] < end and start < trial["trade_end"]
            and _contracts(trial["instruments"]) & instruments]


def looks(conn: db.LedgerConnection) -> list[dict]:
    """The counted trials (counted_trials) by trading window and contracts, for a later version line's ledger, which
    reads no table of this one (docs/plans/carry-holdout-looks-20261225.zh.md): each row the version line of this
    ledger, `trade_start`, `trade_end`, `symbols` (sorted) and its `trials`; first the rows it holds of earlier lines
    (earlier_looks), as they are."""
    line = publish.ledger_line(conn.rows)
    if line is None:
        raise refuse("LEDGER_UNKNOWN", f"{conn.database} names no version line (no line tag), so its looks have no owner")
    groups = Counter((trial["trade_start"], trial["trade_end"], tuple(sorted(trial["instruments"])))
                     for trial in counted_trials(conn)["counted"])
    carried = [{**{name: look[name] for name in ("line", "trade_start", "trade_end")}, "symbols": look["instruments"],
                "trials": look["trials"]} for look in earlier_looks(conn)]
    return [*carried, *({"line": line, "trade_start": start, "trade_end": end, "symbols": list(symbols), "trials": n}
                        for (start, end, symbols), n in sorted(groups.items()))]


def earlier_looks(conn: db.LedgerConnection) -> list[dict]:
    """The looks earlier version lines' ledgers counted (table earlier_look), each with its contracts as `instruments`,
    so that overlapping_trials reads a row as it reads a trial."""
    return [{**row, "instruments": row["symbols"].split(",")} for row in conn.dicts(
        "SELECT line, trade_start, trade_end, symbols, trials FROM earlier_look ORDER BY line, trade_start, trade_end, "
        "symbols")]


def carried_looks(conn: db.LedgerConnection) -> dict:
    """Whose looks this ledger was given when it was made: every earlier version line in earlier_look with its trials,
    whatever they overlap, and a note naming the earlier lines it holds none of (generation.uncounted)."""
    found = [{"line": line, "trials": int(trials)} for line, trials in conn.rows(
        "SELECT line, SUM(trials) FROM earlier_look GROUP BY line ORDER BY line")]
    return {"lines": found, "note": generation.uncounted(publish.ledger_line(conn.rows) or publish.LINE,
                                                         [item["line"] for item in found])}


def line_instruments(conn: db.LedgerConnection, line_id: int) -> set[str] | None:
    """The instruments of a line's research trials; None before its first one."""
    own = lines.line_trials(conn, line_id)["trials"]
    if not own:
        return None
    return {symbol for (symbol,) in conn.rows_in(
        "SELECT DISTINCT symbol FROM trial_instrument WHERE trial_id IN ()", own)}


def _overlapping_line(conn: db.LedgerConnection, line: str | int, counted: Iterable[Mapping]) -> tuple | None:
    """A line's record, the instruments of its research trials and the counted trials that traded one
    of them in a window overlapping its development window; None before its first research trial."""
    record = lines.read_line(conn, line)
    instruments = line_instruments(conn, record["line_id"])
    if instruments is None:
        return None
    start, end = lines.dev_window(record)
    return record, instruments, overlapping_trials(counted, instruments, start, end)


def _owners(conn: db.LedgerConnection, line_id: int, found: Iterable[Mapping]) -> list[int]:
    """The IDs of the lines behind `found`: the line itself and those of its overlapping trials."""
    return sorted({line_id} | {owner for (owner,) in conn.rows_in(
        "SELECT DISTINCT line_id FROM trial WHERE line_id IS NOT NULL AND trial_id IN ()",
        sorted({trial["trial_id"] for trial in found}))})


def sweeps(conn: db.LedgerConnection, line_id: int, found: Sequence[Mapping]) -> int:
    """The variants assessed without a replay on the lines behind `found` (the line itself and the lines of
    its overlapping trials): the sum over their current search_exposure judgments of the largest
    `variants` along each one's supersession chain, so a supersession never lowers it."""
    owners = _owners(conn, line_id, found)
    rows = conn.dicts("SELECT judgment_id, supersedes, variants FROM judgment WHERE kind = 'search_exposure' AND line_id IN "
                      f"({db.marks(owners)}) ORDER BY judgment_id", tuple(owners))
    by_id = {row["judgment_id"]: row for row in rows}
    superseded = {row["supersedes"] for row in rows if row["supersedes"] is not None}
    total = 0
    for row in rows:
        if row["judgment_id"] in superseded:
            continue
        declared: list[int] = []
        link: Mapping | None = row
        while link is not None:
            declared.append(link["variants"])
            link = by_id.get(link["supersedes"])
        total += max(declared)
    return total


def _counts(conn: db.LedgerConnection, record: Mapping, found: Sequence[Mapping]) -> dict:
    """`research_trials`, `all_purpose_trials`, `sweep_variants` and `trials_with_sweeps` of a
    line's overlapping trials (_overlapping_line)."""
    swept = sweeps(conn, record["line_id"], found)
    return {"research_trials": sum(trial["purpose"] == "research" for trial in found), "all_purpose_trials": len(found),
            "sweep_variants": swept, "trials_with_sweeps": len(found) + swept}


def trial_counts(conn: db.LedgerConnection, line: str | int) -> dict | None:
    """The counts of a line's multiple_testing alone (judged_at), which need no return series (_counts). Null before the
    line's first research trial."""
    with judged_at(conn, line) as then:
        overlap = _overlapping_line(then, line, counted_trials(then)["counted"])
        return None if overlap is None else _counts(then, overlap[0], overlap[2])


def _evidenced(conn: db.LedgerConnection, assessed: Mapping[int, Mapping]) -> set[int]:
    """The runs of `assessed` (report.candidates.assess_runs) that carry economic evidence now, or lost it to a failed
    source review alone after their source's holdout ran on their line: the look was taken, so the other candidates
    are judged with it still (docs/plans/lost-evidence-look-20261226.zh.md)."""
    lost = [trial_id for trial_id, reading in assessed.items() if reading["reasons"] and all(
        reason.startswith("SOURCE_REVIEW_FAILED") for reason in reading["reasons"])]
    return {trial_id for trial_id, reading in assessed.items() if reading["economic_evidence_available"]} | {
        trial_id for (trial_id,) in conn.rows_in(
            "SELECT DISTINCT t.trial_id FROM trial t JOIN research_line l ON l.line_id = t.line_id JOIN trial h ON "
            "h.line_id = t.line_id AND h.source_sha256 = t.source_sha256 AND h.purpose = 'history' AND h.trade_start >= "
            "l.dev_end JOIN run r ON r.trial_id = h.trial_id WHERE t.trial_id IN ()", lost)}


def multiple_testing(conn: db.LedgerConnection, line: str | int, counted: Iterable[Mapping],
                     assess: Callable[[list[int]], Mapping[int, Mapping]]) -> dict | None:
    """The trials behind a line's runs: the counted trials (counted_trials) that traded one of the
    instruments of the line's research trials in a trading window overlapping the line's development
    window, across market days and lines (`research_trials`; `all_purpose_trials` adds precheck,
    explore and history trials; `trials_with_sweeps` adds the variants their lines' search_exposure
    judgments declare, `sweeps`). From the trade-window daily returns of the overlapping research
    runs with economic evidence (_evidenced by `assess`) whose returns vary (`runs_with_returns`): the mean squared
    pairwise correlation over common days (`mean_squared_correlation`), the effective rank of a correlation
    matrix of research_trials trials with that mean (`effective_trials`, beside the raw research_trials) and the sample variance of their daily Sharpe ratios
    (`daily_sharpe_variance`), so the counts and the variance come from one population.

    Every stored series is UTC daily, so each run's Sharpe is the report's sharpe_365 over its own
    trade-window days divided by sqrt(365): a per-day Sharpe whatever the window's length, which
    enters a deflated Sharpe only through the tested run's own day count. Null before the line's
    first research trial; nothing is stored."""
    overlap = _overlapping_line(conn, line, counted)
    if overlap is None:
        return None
    record, instruments, found = overlap
    research = [trial for trial in found if trial["purpose"] == "research"]
    evidenced = _evidenced(conn, assess([trial["trial_id"] for trial in research if trial["status"] not in (None, "invalid")]))
    bounds = {trial["trial_id"]: (clock.moment_ns(trial["trade_start"]), clock.moment_ns(trial["trade_end"]))
              for trial in research if trial["trial_id"] in evidenced}
    series: dict[int, dict[int, float]] = {trial_id: {} for trial_id in bounds}
    for trial_id, ts, value in conn.rows_in("SELECT trial_id, ts_event_ns, native_return FROM run_return WHERE "
                                            "trial_id IN ()", bounds):
        if bounds[trial_id][0] <= int(ts) < bounds[trial_id][1]:
            series[trial_id][int(ts)] = float(value)
    daily: dict[int, float] = {}
    for trial_id, days in sorted(series.items()):
        sharpe = measures.sharpe_365([days[day] for day in sorted(days)])
        if sharpe is not None:
            daily[trial_id] = sharpe / math.sqrt(365)
    squared = correlation.mean_squared_correlation([series[trial_id] for trial_id in daily])
    return {"line": record["name"], "dev_start": record["dev_start"], "dev_end": record["dev_end"],
            "instruments": sorted(instruments), **_counts(conn, record, found),
            "runs_with_returns": len(daily), "mean_squared_correlation": squared,
            "effective_trials": correlation.effective_trials(squared, len(research)),
            "daily_sharpe_variance": statistics.variance(daily.values()) if len(daily) > 1 else None}


def deflated_range(returns: Sequence[float], testing: Mapping | None) -> dict | None:
    """One run's deflated Sharpe (measures.deflated_sharpe) over its `returns` (measures.window_returns), at each
    end of the line's multiple-testing reading: `effective_trials` and `trials_with_sweeps`, both with its
    `daily_sharpe_variance`; an end is None when it cannot be computed. `development_passes` is the closing rule's
    development gate on the `effective_trials` end (closing_rule.development; None, undecided, when that end is
    None). None without a reading. The variants assessed without a replay have no return series, so they enter the
    upper end only."""
    if testing is None:
        return None
    found = {name: measures.deflated_sharpe(returns, testing[name], testing["daily_sharpe_variance"])
             for name in ("effective_trials", "trials_with_sweeps")}
    return {**found, "development_passes": closing_rule.development(found["effective_trials"])}


def line_testing(ledger, line: str, at: str | None = None) -> dict:
    """{ledger_commit, multiple_testing, deflated_sharpe}: a line's multiple-testing reading alone and, by trial ID as
    text, the deflated Sharpe range (deflated_range) of each of the line's own passed research runs with economic
    evidence, as `research status` gives them, without its comparison table and the market read behind it. Both move
    with every overlapping trial until the line closes (judged_at), so a run's sealed report cannot hold them."""
    checker = availability.check_identity()
    with db.read_as_of(db.profile(ledger), at) as conn:
        record = lines.read_line(conn, line)  # LINE_UNKNOWN for a bad name
        records = precheck.review_records(conn)
        assess = report_candidates.assessor(conn, checker, records)
        testing = judged(conn, record["line_id"], None, assess)[1]
        passed, _ = report_candidates.passed_research_runs(conn, assess, line_ids=[record["line_id"]])
        ranges = {str(trial_id): deflated_range(measures.window_returns(facts), testing)
                  for trial_id, facts in measures.runs_facts(conn, [row["trial_id"] for row in passed])}
        return {"ledger_commit": db.head_commit(conn), "multiple_testing": testing, "deflated_sharpe": ranges}


def recommendation_line(ledger, judgment_id: int, at: str | None = None) -> str | None:
    """What the message with a recommendation says of its search (#6450), in one line: the trials behind it, each
    recommended candidate's newest run on the line's development window (the line's own before another's) with both ends of its deflated Sharpe
    (deflated_range) and its development gate, and the other lines whose windows overlap. None before the line's first
    research trial."""
    with db.read_as_of(db.profile(ledger), at) as conn:
        (line_id,), = conn.rows("SELECT line_id FROM judgment WHERE judgment_id = %s", (judgment_id,))
        assess = report_candidates.assessor(conn, availability.check_identity(), precheck.review_records(conn))
        counted, reading = judged(conn, line_id, None, assess)
        overlap = _overlapping_line(conn, line_id, counted)
        if overlap is None or reading is None:
            return None
        record, _, found = overlap
        passed, _ = report_candidates.passed_research_runs(conn, assess, lines.dev_window(record), record["universe_rule"])
        own = set(lines.line_trials(conn, line_id)["trials"])  # before another line's run of the same candidate
        newest = {row["candidate"]: row["trial_id"] for row in sorted(passed, key=lambda row: row["trial_id"] in own)}
        named = [name for (name,) in conn.rows(
            "SELECT CONCAT(c.strategy_id, '@', c.revision) FROM judgment_subject s JOIN candidate c ON "
            "c.source_sha256 = s.source_sha256 WHERE s.judgment_id = %s AND s.role = 'recommended' ORDER BY s.seq",
            (judgment_id,))]
        ranges = {trial_id: deflated_range(measures.window_returns(facts), reading) for trial_id, facts in
                  measures.runs_facts(conn, [newest[name] for name in named if name in newest])}
        owners = set(_owners(conn, line_id, found)) - {line_id}
        others = [f"{item['name']} ({'closed' if item['closed'] else 'open'})" for item in lines.lines(conn)
                  if item["line_id"] in owners]
        commit = db.head_commit(conn)
    few, many = _figure(reading["effective_trials"], 1), reading["trials_with_sweeps"]
    said = [f"Trials behind it: {few} effective to {many} with sweeps"]
    for name in named:
        ends = ranges[newest[name]] if name in newest else None
        if ends is None:
            said.append(f"{name} has no run with economic evidence on the development window, so no deflated Sharpe")
            continue
        gate = {True: "passed", False: "not passed", None: "undecided"}[ends["development_passes"]]
        said.append(f"deflated Sharpe of {name} (trial {newest[name]}): {_figure(ends['effective_trials'], 3)} at "
                    f"{few} trials, {_figure(ends['trials_with_sweeps'], 3)} at {many}; this run's development "
                    f"gate, read on the first alone: {gate} (its grid neighbours are not read here)")
    said.append(f"other lines whose windows overlap: {', '.join(others) or 'none'}")
    return "; ".join(said) + f" (ledger commit {commit})."


def _figure(value: float | None, digits: int) -> str:
    return "not computable" if value is None else f"{value:.{digits}f}"
