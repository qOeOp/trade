"""The closing history test read back (`report.history`).

Every number is derived on each read from the sealed history runs (`line history`); nothing is stored. A row is a
candidate of the test (candidates: a participant, ledger.lines.history_participants, whose research run carries economic
evidence now, so one whose source review fails later loses its row; the others are named in
`without_economic_evidence`), a cell the run of one of its segments (_latest, ledger.lines.history_segments): a veto
year counted back from the development period's start, the period again (the control: a row whose control does not
reproduce the research run has no summary), the two-year holdout after it, or the forward segment after the holdout.

A candidate passes the closing rule (report.closing_rule; sharpe-closing-rule-20261220.zh.md) when its research run
passes the development gate, as `research status` reads it (testing.deflated_range), and every whole veto year (_veto)
and the holdout (_holdout) pass, each judged apart; a test without a whole veto year is judged on the others. Annual
return, MARK drawdown and the worst day are readings only, short of equity at zero (_reached_zero). A part year
(_whole_year), another segment shorter than SHORT_DAYS, a year no contract held the declared WARMUP in (`untradable`), a holdout that ends before the
planned one, or sooner before the market's end (`cut`), and a forward segment are shown and judged on nothing. A verdict
needs every reading it is defined on: the summary's `missing` names those not there, a planned segment not replayed
among them (market_days), and leaves it undecided (_summary). Years of the line a participant's data does not cover are
no reading, but `uncovered` names them, so a verdict on fewer years than the line has says so. Once the test moved to a
corrected image (`line history --runtime`), every cell is a run there, and the control must both reproduce the research
run on that run's own image and pass on the corrected one.

`line history` replays every candidate's holdout first and the other segments only of those that may still pass
(closing-holdout-first-20261224.zh.md). Which holdout fails is derived here on each read (_failed), from the readings and
the discount the verdict itself uses; nothing marks it. A segment such a candidate has no run of is `not_run` in its row,
neither a reading nor missing: the holdout alone fails the row, whose veto part stays undecided and whose control was
not checked. Live takes only a candidate whose verdict is decided and true (require_unfalsified).

Picking a candidate by these readings is a choice among the line's candidates, so each holdout carries its deflated
Sharpe (_discount) with their number as the trials, and, for the gate, with the searches that already looked at the
holdout added (_prior_trials). Lines opened in one quarter share a holdout, so another line's explore or closing replays
count there, and so do the looks the ledgers of earlier version lines counted (table earlier_look, from v0.4 on); other
searches do not show. Both count every candidate, also when the test of one participant
alone is read (`source`), and every participant whose holdout ran before it lost its economic evidence: it keeps no row,
but its look was taken (lost-evidence-look-20261226.zh.md).

A closed line is judged on the trials at its closing commit (testing.judged): what other lines run or review
later moves neither its development bar nor its holdout's (#6585). Its own candidates' evidence is read as the ledger stands.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
import statistics

from collections.abc import Callable, Iterable, Mapping

from ledger import db, execution, lines, problems, sealed_runs
from registration import availability, precheck, reproduction, seams as registration_seams
from report import candidates as report_candidates, closing_rule, measures, testing
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


SHORT_DAYS = lines.SHORT_DAYS
FOLLOW_ON = frozenset({"AUDIT_EXIT_NONZERO", "NATIVE_EXIT_NONZERO", "AUDIT_NOT_RUN", "AUDIT_RESULT_MISSING"})
MEASURES = ("annual_return", "mark_max_drawdown", "sharpe_365", "cycles", "plan_win_rate")


def market_days(market, at: str | None = None) -> tuple[date, date, Mapping]:
    """(the market's first day, the day after its latest complete day, registration.seams.coverage) at market day
    `at` (default: its newest): what ledger.lines.history_plan plans a closing history test on (`line close` requires
    its segments at the line's own market day, where `line history` runs by default)."""
    source = registration_seams.current.market(market)
    market_day = source.resolve_day(at)
    first_day, latest = source.days(market_day)
    return first_day, latest + timedelta(days=1), registration_seams.coverage(source, market_day)


def _kind(row: dict, dev_start: datetime, dev_end: datetime, held: datetime) -> str:
    """veto, control, holdout or forward (ledger.lines.history_segments; `held` is the holdout's end)."""
    if row["trade_start"] >= held:
        return "forward"
    if row["trade_start"] >= dev_end:
        return "holdout"
    if row["trade_start"] >= dev_start and row["trade_end"] == dev_end:
        return "control"
    return "veto"


def _veto_year(row: dict) -> str:
    """A veto segment's year, the label of ledger.lines.history_segments: the month a year before its end."""
    return f"{lines.veto_year_start(row['trade_end'].date()):%Y-%m}"


def _whole_year(row: Mapping) -> bool:
    """A veto segment the run's coverage start did not cut (its input starts by the year's start), so one cut only by
    the warm-up is whole (#3760, #3823: else the holdout alone passed a candidate that lost its sole veto year)."""
    return row["input_start"] <= datetime.combine(lines.veto_year_start(row["trade_end"].date()), time())


def _latest(rows: list[dict], kind, image: str | None = None) -> list[dict]:
    """Each segment's latest history trial with a run (`rows` in trial order; a segment by its kind and, for a veto
    segment, its year), else its latest trial: a rerun of an invalid segment (`line history`) supersedes it. Once the
    test moved to `image` (lines.closing_image) only trials there are read, and a segment without one has none. Each
    carries `superseded`, the segment's other history trials, which stay in the ledger."""
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        found = kind(row)
        groups.setdefault((found, _veto_year(row) if found == "veto" else None), []).append(row)
    chosen = []
    for group in groups.values():
        own = [row for row in group if image is None or row["image_ref"] == image]
        if not own:
            continue
        pick = ([row for row in own if row["status"] is not None] or own)[-1]
        chosen.append({**pick, "superseded": [row["trial_id"] for row in group if row is not pick]})
    return sorted(chosen, key=lambda row: row["trial_id"])


def _readings(conn: db.LedgerConnection, trial_ids: Iterable[int], dated: set[int]
              ) -> tuple[dict[int, dict], dict[int, list[tuple[int, float]]], dict[int, str | None], dict[int, datetime]]:
    """({measures, null_reasons}: MEASURES and the worst day (measures.worst_day) of each passed run, why each null, the trade-window daily returns (day, return)
    of each of `dated` among them, each run's fingerprint hash, the start of its first instance, after the
    declared WARMUP), by trial. Every captured byte is
    read and hash checked; a run load_run refuses raises its refusal."""
    ids = sorted(set(trial_ids))
    read, returns, prints, starts = {}, {}, {}, {}
    for at in range(0, len(ids), report_candidates.CAPTURES_CHUNK):
        for trial_id, loaded in sealed_runs.load_runs(conn, ids[at:at + report_candidates.CAPTURES_CHUNK]).items():
            if isinstance(loaded, Refusal):
                raise loaded
            facts = measures.facts_of(loaded)
            derived = measures.derive_measures(facts, wanted=MEASURES)
            found = {**{key: derived[key]["value"] for key in MEASURES},
                     "worst_day_return": measures.worst_day(measures.window_returns(facts))}
            read[trial_id] = {"measures": found, "null_reasons": {key: derived[key]["null_reason"] if key in derived else
                              "NO_TRADE_DAY: no daily return in the trade window" for key in found if found[key] is None}}
            prints[trial_id] = reproduction.fingerprint_hash(facts["capture"])
            summary = problems.json_object(problems.sealed(facts["capture"], problems.SUMMARY)) or {}
            if instances := summary.get("trade_start_by_strategy"):
                starts[trial_id] = datetime(1970, 1, 1) + timedelta(microseconds=min(instances.values()) // 1000)
            if trial_id in dated:
                returns[trial_id] = [(ts, value) for ts, value, _ in facts["returns"]
                                     if facts["trade_start_ns"] <= ts < facts["trade_end_ns"]]
    return read, returns, prints, starts


def _years(returns: list[tuple[int, float]], start: datetime) -> list[dict]:
    """A holdout's years one by one from its trade start (the last one as far as it goes), from its daily returns:
    each year's `annual_return` (annualised over its days, as measures.annual_return) and `close_drawdown` (the
    largest fall of the daily-close equity within the year; the mark drawdown is sealed for the whole run alone), `short`
    under SHORT_DAYS as other segments. A year from 29 February ends on 28 February. They describe the holdout and
    decide nothing: its verdict reads the whole two years."""
    found: list[dict] = []
    begin = start
    while returns and clock.moment_ns(begin) <= returns[-1][0]:
        end = begin.replace(year=begin.year + 1, day=min(begin.day, 28) if begin.month == 2 else begin.day)
        values = [value for ts, value in returns if clock.moment_ns(begin) <= ts < clock.moment_ns(end)]
        equity = peak = 1.0
        fall = 0.0
        for value in values:
            equity *= 1 + value
            peak = max(peak, equity)
            fall = max(fall, 1 - equity / peak)
        if values:
            found.append({"label": begin.strftime("%Y-%m"), "days": len(values), "short": len(values) < SHORT_DAYS,
                          "annual_return": measures.annual_return(equity, len(values)), "close_drawdown": fall})
        begin = end
    return found


def causes(failure_reasons) -> list[str]:
    """What made a run invalid, one name per kind: an audit finding's (UNPROTECTED_POSITION, FILL_ABOVE_BAR_VOLUME,
    ...), a refusal's code, or the runner's refusal reason (WARMUP_INSUFFICIENT); what only follows another failure (the
    audit's exit, the native exit, an audit not run or without a result) is left out unless nothing else is named."""
    found: list[str] = []
    for reason in db.json_column(failure_reasons) or []:
        code, locator = reason.get("code"), str(reason.get("locator") or "")
        if code in FOLLOW_ON:
            continue
        name = locator.split(":", 1)[0] if code == "AUDIT_FINDINGS" and ":" in locator else \
            locator.split(":", 1)[1] if code == "RUNNER_REFUSED" and ":" in locator else code
        if name and name not in found:
            found.append(name)
    return found or [str(reason.get("code")) for reason in db.json_column(failure_reasons) or []][:1]


def _fingerprints(conn: db.LedgerConnection, trial_ids: list[int]) -> dict[int, str | None]:
    """Each trial's fingerprint hash, every captured byte read and hash checked; a refused capture raises."""
    prints = {}
    chunk = report_candidates.CAPTURES_CHUNK
    for at in range(0, len(trial_ids), chunk):
        for trial_id, capture in execution.read_captures(conn, trial_ids[at:at + chunk]).items():
            if isinstance(capture, Refusal):
                raise capture
            prints[trial_id] = reproduction.fingerprint_hash(capture)
    return prints


def _cell(row: dict, kind: str, readings: Mapping[int, dict], holdout_until: datetime | None = None,
          starts: Mapping[int, datetime] = {}) -> dict:
    """One history run's cell with its `readings` (_readings) when it passed. A holdout is `cut` when it ends before
    `holdout_until` (the planned holdout's end, or the market's end when sooner). A veto year counts its days from its
    run's first instance (`starts`, _readings), and is `untradable` when the engine refused it for want of warm-up."""
    start = starts.get(row["trial_id"], row["trade_start"]) if kind == "veto" else row["trade_start"]
    cell = {"trial_id": row["trial_id"], "kind": kind, "label": _veto_year(row) if kind == "veto" else kind, "trade_start": row["trade_start"].isoformat(), "trade_end": row["trade_end"].isoformat(),
            "status": row["status"], "whole_year": kind == "veto" and _whole_year(row),
            "short": (row["trade_end"] - start).days < SHORT_DAYS,
            "untradable": kind == "veto" and problems.warmup_never_held(db.json_column(row.get("failure_reasons"))),
            "cut": kind == "holdout" and holdout_until is not None and row["trade_end"] < holdout_until}
    if row["status"] == "passed":
        cell.update(readings[row["trial_id"]])
    elif row["status"] == "invalid":
        cell["causes"] = causes(row.get("failure_reasons"))
    return cell


def _discount(holdouts: Mapping[str, int | None], returns: Mapping[int, list[float]], prior: int | None
              ) -> tuple[dict[str, tuple[float | None, float | None]], dict]:
    """Each participant's holdout deflated Sharpe (by source, from its countable holdout run in `holdouts`) at the
    participant count, and at the participant count plus the `prior` trials that already looked at the holdout (None
    when not read), both with the sample variance of the participants' per-day holdout Sharpe ratios; and the line's
    `discount`: the counts and the variance."""
    daily = [sharpe / math.sqrt(365) for trial in holdouts.values() if trial is not None
             for sharpe in [measures.sharpe_365(returns[trial])] if sharpe is not None]
    variance = statistics.variance(daily) if len(daily) > 1 else None
    trials = len(holdouts)
    found = {sha: (None, None) if trial is None else (
        measures.deflated_sharpe(returns[trial], trials, variance),
        None if prior is None else measures.deflated_sharpe(returns[trial], trials + prior, variance))
        for sha, trial in holdouts.items()}
    return found, {"trials": trials, "trials_with_prior": None if prior is None else trials + prior,
                   "holdouts_with_returns": len(daily), "daily_sharpe_variance": variance}


def _failed(held: datetime, holdouts: Mapping[str, dict | None],
            deflated: Mapping[str, tuple[float | None, float | None]]) -> set[str]:
    """The candidates (by source) whose own holdout fails its gate, so that no other segment can make them pass: a
    passed run over the whole planned holdout (to `held`) whose deflated Sharpe with prior trials (`deflated`, _discount)
    is under the gate. `holdouts` is each candidate's holdout trial (_latest). A gate that cannot be computed, an invalid
    run and a holdout cut short fail nobody."""
    return {sha for sha, row in holdouts.items() if row is not None and row["trade_end"] >= held
            and closing_rule.holdout(deflated[sha][1]) is False}


def not_run(item: Mapping, failed: set[str]) -> bool:
    """Whether a segment of lines.history_plan stays without a run since its candidate's holdout failed (`failed`:
    _failed): neither `line history` replays it nor `line close` requires it."""
    return (item["window"] is not None and item["done"] is None and item["kind"] != "holdout"
            and item["source_sha256"] in failed)


def _reached_zero(read: Mapping) -> bool:
    """Whether a run's equity reached zero, the whole account lost, whatever came after: a day's return of -1 or less, or
    a drawdown of 1 or more at a bar's MARK (`read`: a run's measures, _readings)."""
    return max(-(read["worst_day_return"] or 0), read["mark_max_drawdown"] or 0) >= 1


def _year_return(cell: Mapping) -> float | None:
    """A veto year's annual return; -1 when its equity reached zero."""
    return -1.0 if _reached_zero(cell["measures"]) else cell["measures"]["annual_return"]


def _veto(cells: list[dict], planned: Mapping[str, bool]) -> tuple[dict, list[str]]:
    """The whole veto years' counts, readings and verdict (an `untradable` one is none, _cell), and the years the
    verdict lacks (`veto YEAR`): the `planned` years (history_plan's veto segments with something to trade, each with
    whether it is a whole year no run covers) without a history trial, those of them whose run traded a part
    year or under SHORT_DAYS (the market's data grew back since: #6351), whole years without a passed run or without an annual return, and part years without a passed run (an
    audit failure such as UNPROTECTED_POSITION, 20261120-01), which block only a passing verdict (#4072). A passed part
    year is not a year; a `short` whole year is shown and judged on nothing (#3823), but needs its passed run (#4096).
    Each whole year read of SHORT_DAYS or more carries `passes` (closing_rule.veto_year); the part fails on any year that
    does not. `whole_years` counts every whole veto year replayed, read or not."""
    replayed = {cell["label"]: cell for cell in cells if cell["kind"] == "veto"}
    tradable = {label: cell for label, cell in replayed.items() if not cell["untradable"]}
    years = [cell for cell in tradable.values() if cell["whole_year"]]
    read = [cell for cell in years if cell["status"] == "passed"]
    for cell in read:
        cell["passes"] = None if cell["short"] else closing_rule.veto_year(_year_return(cell))
    judged = [cell for cell in read if cell["passes"] is not None]
    annual = [value for cell in judged if (value := _year_return(cell)) is not None]
    drawdown, days = ([value for cell in read if (value := cell["measures"][name]) is not None]
                      for name in ("mark_max_drawdown", "worst_day_return"))
    whole = {label for label, cell in tradable.items() if cell["status"] == "passed"
             and (cell in judged or cell["short"] or not cell["whole_year"])}
    unread = {label for label, left in planned.items()
              if label not in replayed or left and (not replayed[label]["whole_year"] or replayed[label]["short"])}
    missing = sorted(f"veto {year}" for year in unread | (tradable.keys() - whole))
    losing = sum(not cell["passes"] for cell in judged)
    return {"whole_years": len(years), "profitable_years": sum(value > 0 for value in annual), "losing_years": losing,
            "median_annual_return": statistics.median(annual) if annual else None,
            "worst_annual_return": min(annual, default=None), "worst_mark_max_drawdown": max(drawdown, default=None),
            "worst_day_return": min(days, default=None),
            "passes": None if not years else False if losing else None if missing else True}, missing


def _countable(cell: dict) -> bool:
    """The holdout cell a verdict reads: a passed run of SHORT_DAYS or more that is not cut (_cell)."""
    return cell["kind"] == "holdout" and cell["status"] == "passed" and not cell["short"] and not cell["cut"]


def _holdout(cells: list[dict], deflated: tuple[float | None, float | None] | None) -> tuple[dict, list[str]]:
    """The holdout's readings and verdict (closing_rule.holdout on `deflated`'s second, the deflated Sharpe with its
    prior trials), and what the verdict lacks: `holdout` without a countable run (_countable); with one, `other holdouts`
    while another candidate's has no run (`deflated` None, _gate), else `holdout deflated Sharpe` when it is undefined
    (under two participants' holdouts with returns, the earlier searches not read, or its own series unusable) or
    withheld (its equity reached zero, _gate)."""
    judged = next(filter(_countable, cells), None)
    read = {} if judged is None else judged["measures"]
    plain, prior = deflated or (None, None)
    passes = None if judged is None else closing_rule.holdout(prior)
    if judged is not None:
        judged["passes"] = passes
    return ({**{name: read.get(name) for name in ("annual_return", "mark_max_drawdown", "worst_day_return")},
             "deflated_sharpe": plain, "deflated_sharpe_with_prior_trials": prior, "passes": passes},
            ["holdout"] if judged is None else [] if passes is not None else
            ["other holdouts" if deflated is None else "holdout deflated Sharpe"])


def _summary(cells: list[dict], development: float | None, deflated: tuple[float | None, float | None] | None,
             control: bool, planned: Mapping[str, bool], uncovered: Iterable[str] = (), skipped: Iterable[str] = ()) -> dict:
    """The development, veto and holdout verdicts and the combined one (`planned`: the veto years the test plans, _veto;
    `development`: the research run's deflated Sharpe at the line's effective trial count, testing.deflated_range;
    `deflated`: the holdout's two deflated Sharpe ratios, _gate).
    `missing` names what the combined verdict lacks, in the order `development deflated Sharpe` (it cannot be computed),
    veto years, `control` (no control run, or on a corrected
    image no passed one: `control` False), then the holdout's (_holdout). The combination is a three-valued `and` (#3895, owner
    2026-11-29): with a reading missing, a part decided failing still decides it (passes False,
    judged_on the parts that fail), since no missing reading can change that; but not without a
    control run, which may yet void the row (line_history); otherwise it is undecided (passes and judged_on
    None). A passing verdict's `judged_on` names what it read: every part, or those but the veto when the test has no
    whole veto year to judge. The veto part names its `uncovered` years:
    whole years of the line its participant's data did not cover (history_plan) or left untradable, so read in no
    verdict of it. The segments `skipped` since the holdout failed (not_run, by label) are not missing, and that failure
    decides without them, the control included; the veto part is still undecided without its years."""
    skipped = {label for label in skipped if label != "forward"}  # no verdict reads a forward segment
    unchecked = any(label.startswith("development") for label in skipped)
    (veto, years), (holdout, held) = _veto(cells, planned), _holdout(cells, deflated)
    veto["uncovered"] = sorted({*uncovered, *(
        cell["label"] for cell in cells if cell["untradable"] and cell["whole_year"])})
    parts = {"development": {"deflated_sharpe": development, "passes": closing_rule.development(development)},
             "veto": veto, "holdout": holdout}
    missing = [*(["development deflated Sharpe"] if development is None else []),
               *(year for year in years if year.removeprefix("veto ") not in skipped),
               *([] if control or unchecked else ["control"]), *held]
    failing = [name for name, part in parts.items() if part["passes"] is False]
    passes, judged = None, None
    if failing and (skipped or control):
        passes, judged = False, " and ".join(failing)
    elif not missing:
        passes, judged = True, " and ".join(name for name in parts if name != "veto" or veto["worst_annual_return"] is not None)
    return {**parts, "passes": passes, "judged_on": judged, "missing": missing}


def _control_reproduces(prints: Mapping[int, str | None], control: dict | None, run_id: int) -> bool | None:
    """The control's whole fingerprint equals the research run's (both on the run's image), from their hashes; None
    without a control run (no control trial, or one an interrupted test left without a run: #3761)."""
    if control is None or control["status"] is None:
        return None
    mine = prints[control["trial_id"]]
    return mine is not None and mine == prints[run_id]


def _closing_steps(conn: db.LedgerConnection, name: str, rows: list[dict],
                   controls: Mapping[str, dict | None]) -> list[str]:
    """What the user must know before an open line closes: each row whose control does not reproduce
    its research run, so it has no verdict, and why (#6022). It refuses nothing."""
    steps = []
    for row in rows:
        control, retry = controls[row["source_sha256"]], ""
        if control is None or row["control_reproduces"] is not False:
            continue
        if control["status"] == "invalid":
            why = f"it is invalid: {', '.join(causes(control['failure_reasons']))}"
            retry = f" `line history --line {name}` replays it once more unless that would repeat it."
        else:
            tables = {trial: db.json_column(stored) or {} for trial, stored in conn.rows_in(
                "SELECT trial_id, fingerprints FROM run WHERE trial_id IN ()", [control["trial_id"], row["run"]])}
            found = reproduction.differing_tables(tables[control["trial_id"]], tables[row["run"]])
            why = f"they differ in {', '.join(found) or 'their fingerprints'}"
        steps.append(f"{row['candidate'] or row['source_sha256'][:12]} has no verdict: its control trial "
                     f"{control['trial_id']} does not reproduce its research run {row['run']} ({why}), so its veto and "
                     f"holdout decide nothing.{retry} A closing cannot be redone: tell the user this and get their "
                     f"answer before `line close --line {name}`.")
    return steps


def _prior_trials(conn: db.LedgerConnection, line_id: int, dev_end: datetime, end: datetime, own: set[int],
                  counted: list[dict]) -> dict | None:
    """`holdout_prior_trials`: the counted trials on the line's instruments (testing.line_instruments) whose trading
    window overlaps [dev_end, end), the holdout, the line's own history trials (`own`) left out, by line (null for a
    trial on none) and purpose, and the looks of earlier version lines' ledgers that do (testing.earlier_looks), by version
    line, beside every line whose looks the ledger was given (testing.carried_looks); None before the line's first research trial."""
    instruments = testing.line_instruments(conn, line_id)
    if instruments is None:
        return None
    found = [trial["trial_id"] for trial in testing.overlapping_trials(counted, instruments, dev_end, end)
             if trial["trial_id"] not in own]
    groups: dict[tuple, int] = {}
    for name, purpose in conn.rows_in("SELECT l.name, t.purpose FROM trial t LEFT JOIN research_line l "
                                      "ON l.line_id = t.line_id WHERE t.trial_id IN ()", found):
        groups[(name, purpose)] = groups.get((name, purpose), 0) + 1
    earlier: dict[str, int] = {}
    for look in testing.overlapping_trials(testing.earlier_looks(conn), instruments, dev_end, end):
        earlier[look["line"]] = earlier.get(look["line"], 0) + look["trials"]
    return {"trials": len(found) + sum(earlier.values()), "instruments": sorted(instruments),
            "carried_looks": testing.carried_looks(conn),
            "earlier_lines": [{"line": line, "trials": n} for line, n in sorted(earlier.items())],
            "by_line": [{"line": name, "purpose": purpose, "trials": n} for (name, purpose), n in
                        sorted(groups.items(), key=lambda item: (item[0][0] is None, item[0]))]}


def candidates(conn: db.LedgerConnection, line_id: int, checker: Mapping | None = None,
               records: list | None = None) -> tuple[list[dict], list[dict]]:
    """A line's history participants (lines.history_participants) by the economic evidence of the research run each
    is replayed from, judged now as `research status` judges it (report.candidates.assess_runs): those with it, the
    candidates the test replays and judges, and those without, as {source_sha256, candidate (ID@N), run, reasons}.
    `checker` (availability.check_identity) and `records` (precheck.review_records) are what a caller reading
    several lines reads once."""
    participants = lines.history_participants(conn, line_id)
    assessed = report_candidates.assess_runs(
        conn, [item["trial_id"] for item in participants],
        availability.check_identity() if checker is None else checker,
        precheck.review_records(conn) if records is None else records)
    names = {sha: f"{strategy}@{revision}" for sha, strategy, revision in conn.rows(
        "SELECT source_sha256, strategy_id, revision FROM candidate")}
    kept, without = [], []
    for item in participants:
        value = assessed[item["trial_id"]]
        if value["economic_evidence_available"]:
            kept.append({**item, "candidate": names.get(item["source_sha256"])})
        else:
            without.append({"source_sha256": item["source_sha256"], "candidate": names.get(item["source_sha256"]),
                            "run": item["trial_id"], "reasons": value["reasons"]})
    return kept, without


def qualified(conn: db.LedgerConnection, line_id: int) -> list[dict]:
    """The candidates alone (candidates): the participants `line history` replays and `line close` requires."""
    return candidates(conn, line_id)[0]


def _trials_of(conn: db.LedgerConnection, record: Mapping, every: list[dict]) -> tuple:
    """(the line's history trials, the image its test moved to or None, the kind of a trial's segment (_kind), the latest
    trial per segment (_latest) of each candidate of `every` and of each source whose holdout has a run though it is no
    candidate now, on whatever image that ran)."""
    dev_start, dev_end = lines.dev_window(record)
    held = datetime.combine(lines.holdout_end(dev_end.date()), time())
    found = lines.history_trials(conn, record["line_id"])
    image = lines.closing_image(conn, record["line_id"])

    def kind(row: dict) -> str:
        return _kind(row, dev_start, dev_end, held)
    images: dict[str, str | None] = {row["source_sha256"]: None for row in found
                                     if row["status"] is not None and row["trade_start"] >= dev_end}
    images.update((item["source_sha256"], image) for item in every)
    return found, image, kind, {sha: _latest([row for row in found if row["source_sha256"] == sha], kind, on)
                                for sha, on in images.items()}


def _gate(conn: db.LedgerConnection, record: Mapping, trials: tuple, readings: Mapping[int, dict],
          returns: Mapping[int, list[tuple[int, float]]], after_last: date, counted: list[dict] | None) -> tuple:
    """The holdout gate over every candidate's countable holdout run (`trials`: _trials_of; their `readings` and
    `returns`: _readings): (each one's deflated Sharpes and the `discount`, _discount; the holdout's prior trials,
    _prior_trials; the candidates that fail, _failed). It reads them all: while one has no run nobody is judged (None),
    but on a closed line, which had them all, one that lacks it regained its evidence since and can run no more."""
    found, _, kind, segments = trials
    dev_end = lines.dev_window(record)[1]
    held = datetime.combine(lines.holdout_end(dev_end.date()), time())
    until = min(held, datetime.combine(after_last, time()))
    holdouts = {sha: next((row for row in own if kind(row) == "holdout"), None) for sha, own in segments.items()}
    daily = {trial: [value for _, value in dated] for trial, dated in returns.items()}
    prior = None if counted is None else _prior_trials(
        conn, record["line_id"], dev_end, held, {row["trial_id"] for row in found}, counted)
    deflated, discount = _discount(
        {sha: row["trial_id"] if row is not None and _countable(_cell(row, "holdout", readings, until)) else None
         for sha, row in holdouts.items()}, daily, None if prior is None else prior["trials"])
    if not record["closed"] and any(row is None or row["status"] is None for row in holdouts.values()):
        return dict.fromkeys(holdouts), discount, prior, set()
    for sha, row in holdouts.items():
        if row is not None and row["status"] == "passed":
            read = readings[row["trial_id"]]["measures"]
            # A series that does not compound to the equity decides nothing: past zero, a loss reads as a gain. One that
            # does, of an account at zero within a day, takes away a pass alone: a holdout it fails stays failed.
            if read["annual_return"] is None or _reached_zero(read) and closing_rule.holdout(deflated[sha][1]) is not False:
                deflated[sha] = (None, None)
    return deflated, discount, prior, _failed(held, holdouts, deflated)


def failed_holdouts(conn: db.LedgerConnection, line_id: int, days: tuple[date, date, Mapping],
                    every: list[dict] | None = None) -> set[str]:
    """The candidates of a line's closing history test whose holdout fails its gate now (_failed), as line_history
    reads them on `days` (market_days), from their holdout runs alone: the ones `line history` starts no other segment of and
    `line close` takes without the rest (not_run). `every`: the candidates when already read (qualified)."""
    record = lines.read_line(conn, line_id)
    every = qualified(conn, line_id) if every is None else every
    trials = _trials_of(conn, record, every)
    _, _, kind, segments = trials
    passed = {row["trial_id"] for own in segments.values() for row in own
              if kind(row) == "holdout" and row["status"] == "passed"}
    readings, returns, _, _ = _readings(conn, passed, passed)
    failed = _gate(conn, record, trials, readings, returns, days[1], testing.counted_trials(conn)["counted"])[3]
    return failed & {item["source_sha256"] for item in every}


def planned(conn: db.LedgerConnection, line_id: int, days: tuple[date, date, Mapping]) -> tuple[list[dict], set[str]]:
    """(the segments of the candidates' plan with something to trade, those candidates whose failed holdout spares them
    the segments without a run: not_run): nobody while a holdout has no run (_gate, not read with no segment missing)."""
    every = qualified(conn, line_id)
    plan = [item for item in lines.history_plan(conn, line_id, *days, every) if item["window"] is not None]
    missing = {item["kind"] for item in plan if item["done"] is None}
    return plan, set() if not missing or "holdout" in missing else failed_holdouts(conn, line_id, days, every)


def unreplayed(conn: db.LedgerConnection, line_id: int, days: tuple[date, date, Mapping]) -> list[dict]:
    """The segments `line close` still asks a run of (planned)."""
    plan, failed = planned(conn, line_id, days)
    return [item for item in plan if item["done"] is None and not not_run(item, failed)]


def line_history(conn: db.LedgerConnection, line: str | int, counted: list[dict] | None, checker: Mapping,
                 records: list, days: tuple[date, date, Mapping], source: str | None = None, gated: bool = True) -> dict:
    """One line's closing history test: its candidates (candidates) with their history cells and summaries,
    ordered by development-period Sharpe, and the participants without economic evidence; its research trial count and the
    earlier searches of its holdout among `counted` (testing.counted_trials' counted trials, for a closed line those at its
    closing instead, testing.judged; None: not read, `holdout_prior_trials` None, and
    no development gate or holdout is decided). `days` (market_days) are the market days the test is planned on. With `source`, the test
    of that participant alone: its row's cells and summary are the whole test's, since each participant's plan,
    segments, readings and control are its own, and of the others only their countable holdout runs are read, for the
    holdout `discount` they share, and the returns the line's multiple-testing reading takes (what decision reads,
    without loading every other participant's runs: #4911). Without `gated` no development gate is decided: the line's
    multiple-testing reading, a third of the whole, is not read."""
    record = lines.read_line(conn, line)
    held = datetime.combine(lines.holdout_end(date.fromisoformat(record["dev_end"])), time())
    holdout_until = min(held, datetime.combine(days[1], time()))
    rows: list[dict] = []
    every, without = candidates(conn, record["line_id"], checker, records)
    kept = [item for item in every if source is None or item["source_sha256"] == source]
    without = [item for item in without if source is None or item["source_sha256"] == source]
    trials = _trials_of(conn, record, every)
    found, image, kind, segments = trials
    researched = {row["trial_id"]: {**row, "status": "passed"} for row in conn.rows_in(
        "SELECT trial_id, image_ref, trade_start, trade_end FROM trial WHERE trial_id IN ()",
        [participant["trial_id"] for participant in kept], dicts=True)}
    # Only a control on the research run's own image can reproduce that run, so a moved test keeps reading it.
    controls = {item["source_sha256"]: next(iter(_latest(
        [row for row in found if row["source_sha256"] == item["source_sha256"] and kind(row) == "control"], kind,
        researched[item["trial_id"]]["image_ref"])), None) for item in kept}
    mine = {item["source_sha256"] for item in kept}
    passed = [row for sha, own in segments.items() for row in own if row["status"] == "passed"
              and (sha in mine or kind(row) == "holdout")]
    readings, returns, prints, starts = _readings(
        conn, [*researched, *(row["trial_id"] for row in passed)],
        {*researched, *(row["trial_id"] for row in passed if kind(row) == "holdout")})
    tests = None
    if counted is not None:
        counted, tests = testing.judged(conn, record["line_id"], counted,
                                        report_candidates.assessor(conn, checker, records) if gated else None)
    prints.update(_fingerprints(conn, [control["trial_id"] for control in controls.values()
                                       if control is not None and control["status"] is not None
                                       and control["trial_id"] not in prints]))
    deflated, discount, prior, failed = _gate(conn, record, trials, readings, returns, days[1], counted)
    planned: dict[str, dict[str, bool]] = {}
    uncovered: dict[str, list[str]] = {}
    skipped: dict[str, list[str]] = {}
    progress = {"segments": 0, "with_run": 0, "invalid": 0, "not_run": 0}
    replayed: set[str] = set()  # by a control on the run's own image that `line history` has not left to replay again
    for item in lines.history_plan(conn, record["line_id"], *days, kept):
        if not_run(item, failed):
            progress["not_run"] += 1
            skipped.setdefault(item["source_sha256"], []).append(item["label"])
        elif item["window"] is not None:
            progress["segments"] += 1
            progress["with_run"] += item["status"] is not None
            progress["invalid"] += item["status"] == "invalid"
        if item["kind"] == "control" and not item["moved"] and item["status"] is not None:
            replayed.add(item["source_sha256"])
        if item["kind"] == "veto" and item["window"] is not None:
            planned.setdefault(item["source_sha256"], {})[item["label"]] = (
                item["done"] is None and _whole_year(item["window"]))
        if item["uncovered"]:
            uncovered.setdefault(item["source_sha256"], []).append(item["label"])
    for participant in kept:
        own, control = segments[participant["source_sha256"]], controls[participant["source_sha256"]]
        cells = [{**_cell(row, kind(row), readings, holdout_until, starts), "superseded": row["superseded"]} for row in own]
        for cell, row in zip(cells, own, strict=True):
            if cell["kind"] == "holdout" and row["trial_id"] in returns:
                cell["years"] = _years(returns[row["trial_id"]], row["trade_start"])
        development = _cell(researched[participant["trial_id"]], "development", readings)
        gate = testing.deflated_range([value for _, value in returns[participant["trial_id"]]], tests)
        reproduces = _control_reproduces(prints, control, participant["trial_id"])
        rows.append({"source_sha256": participant["source_sha256"], "candidate": participant["candidate"],
                     "run": participant["trial_id"],
                     "development": development, "cells": cells, "control_reproduces": reproduces,
                     "not_run": skipped.get(participant["source_sha256"], []),
                     "summary": None if reproduces is False else _summary(
                         cells, None if gate is None else gate["effective_trials"],
                         deflated[participant["source_sha256"]], reproduces is True and any(
                             cell["kind"] == "control" and (image is None or cell["status"] == "passed") for cell in cells),
                         planned.get(participant["source_sha256"], {}),
                         uncovered.get(participant["source_sha256"], []),
                         skipped.get(participant["source_sha256"], ()))})
    rows.sort(key=lambda row: (row["development"]["measures"]["sharpe_365"] is None,
                               -(row["development"]["measures"]["sharpe_365"] or 0), row["run"]))
    research = conn.one("SELECT COUNT(*) AS n FROM trial WHERE purpose = 'research' AND line_id = %s",
                        (record["line_id"],))
    return {"line": record["name"], "closed": record["closed"],
            "image": image, "dev_start": record["dev_start"], "dev_end": record["dev_end"], "participants": len(every),
            "research_trials": research["n"] if research else 0, "discount": discount,
            "holdout_prior_trials": prior, "progress": progress,
            "next_actions": [] if record["closed"] else _closing_steps(
                conn, record["name"], [row for row in rows if row["source_sha256"] in replayed], controls),
            "rows": rows, "without_economic_evidence": without}


def decision(source_sha256: str, tested: list[dict]) -> dict:
    """The closing history test's decision on one source from the readings (line_history) of the lines that tested it
    (`tested`): {state, line, candidate, judged_on, missing}. `falsified` names the first line that judged it
    failing the closing rule (passes false); else `passed` names the first line that judged it passing; else
    `undecided`, its `missing` naming per line what the verdict lacks: the summary's `missing`, `control` for a
    control that does not reproduce the research run (no summary), `economic evidence` for a source the test no
    longer judges; or, when no line has a history trial of it, `line history` (it decides only a participant
    of an open line, lines.history_participants)."""
    undecided: list[str] = []
    passed = None
    for found in tested:
        row = next((row for row in found["rows"] if row["source_sha256"] == source_sha256), None)
        summary = row["summary"] if row else None
        decided = summary is not None and summary["passes"] is not None
        if row is None:
            undecided.append(f"{found['line']}: economic evidence")
        elif summary is None:
            undecided.append(f"{found['line']}: control")
        elif not decided:
            undecided += [f"{found['line']}: {item}" for item in summary["missing"]]
        if row is not None and summary is not None and decided and (summary["passes"] is False or passed is None):
            reading = {"state": "passed" if summary["passes"] else "falsified", "line": found["line"],
                       "candidate": row["candidate"], "judged_on": summary["judged_on"], "missing": []}
            if reading["state"] == "falsified":
                return reading
            passed = reading
    return passed or {"state": "undecided", "line": None, "candidate": None, "judged_on": None,
                      "missing": undecided or ["line history"]}


def verdict(source_sha256: str, tested: list[dict]) -> dict:
    """decision() as a check: {line, judged_on} of a line that judged the source passing the closing rule, else
    CANDIDATE_FALSIFIED (one judged it failing) or HISTORY_UNDECIDED (none decided it; `missing` says what)."""
    found = decision(source_sha256, tested)
    if found["state"] == "falsified":
        raise refuse("CANDIDATE_FALSIFIED", f"{found['candidate']} fails the closing rule of {found['line']} in its "
                                            f"closing history test (failing: {found['judged_on']})",
                     missing=(found["line"],))
    if found["state"] == "undecided":
        missing = tuple(found["missing"])
        raise refuse("HISTORY_UNDECIDED", "the closing history test has not decided this candidate: "
                                          + "; ".join(missing), missing=missing)
    return {"line": found["line"], "judged_on": found["judged_on"]}


def tested_lines(conn: db.LedgerConnection, source_sha256: str, market) -> list[dict]:
    """line_history of this source alone on every line with a history trial of it, read on `conn` with the test
    planned on `market`'s days (market_days, read only when such a line exists) and the earlier searches of each
    holdout counted (testing.counted_trials): what decision reads of each."""
    named = [line_id for (line_id,) in conn.rows(
        "SELECT DISTINCT line_id FROM trial WHERE purpose = 'history' AND source_sha256 = %s ORDER BY line_id",
        (source_sha256,))]
    if not named:
        return []
    checker, records, days = availability.check_identity(), precheck.review_records(conn), market_days(market)
    counted = testing.counted_trials(conn)["counted"]
    return [line_history(conn, line_id, counted, checker, records, days, source_sha256) for line_id in named]


def require_unfalsified(conn: db.LedgerConnection, source_sha256: str, market) -> dict:
    """verdict() over tested_lines(): Live takes only a candidate that its line's closing
    history test decided and did not falsify (20261120-05, user 2026-11-21)."""
    return verdict(source_sha256, tested_lines(conn, source_sha256, market))


def without_holdout(found: dict) -> dict:
    """research_history's answer without what its tests read past the development period, which every line opened in
    the same quarter holds out: the holdout and forward cells, the summary's readings and verdicts of them (its veto
    part stays) and the holdout `discount`. Each line's `withheld` names the cells left out. Which segments a candidate
    has tells whether its holdout failed once one stays `not_run`, so such a line shows no cell, veto part, control or progress."""
    shown = []
    for line in found["lines"]:
        if any(row["not_run"] for row in line["rows"]):
            shown.append({**line, "discount": None, "progress": None, "next_actions": [], "withheld": sorted(
                {cell["kind"] for row in line["rows"] for cell in row["cells"]}), "rows": [
                    {**row, "cells": [], "control_reproduces": None, "not_run": [], "summary": None}
                    for row in line["rows"]]})
            continue
        rows = [{**row, "cells": [cell for cell in row["cells"] if cell["kind"] in ("veto", "control")],
                 "summary": row["summary"] and {**dict.fromkeys(row["summary"]), "veto": row["summary"]["veto"]}}
                for row in line["rows"]]
        shown.append({**line, "discount": None, "rows": rows, "withheld": sorted(
            {cell["kind"] for row in line["rows"] for cell in row["cells"]} - {"veto", "control"})})
    return {**found, "lines": shown}


def research_history(ledger, market: Callable[[], dict], at: str | None = None, line: str | None = None,
                     gated: bool = True) -> dict:
    """`research history`: the closing history test of `line`, or of every line with history trials, planned on the
    days of the market `market()` names, resolved only when a line is named or has history trials. Without
    `gated`, as line_history's."""
    with db.read_as_of(db.profile(ledger), at) as conn:
        commit = db.head_commit(conn)
        counted = testing.counted_trials(conn)["counted"]
        checker, records = availability.check_identity(), precheck.review_records(conn)
        named: list[str] = [line] if line is not None else [name for (name,) in conn.rows(
            "SELECT DISTINCT l.name FROM research_line l JOIN trial t ON t.line_id = l.line_id "
            "WHERE t.purpose = 'history' ORDER BY l.name")]
        found = []
        if named:
            days = market_days(market())
            found = [line_history(conn, name, counted, checker, records, days, gated=gated) for name in named]
    return {"ledger_commit": commit, "short_days": SHORT_DAYS, "lines": found}
