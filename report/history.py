"""The closing history test read back (`report.history`).

Every number comes from the sealed history runs (`line history`) and is derived on read; nothing is
stored. A row is a participant of a line's test, a cell one of its history runs: a veto segment (a year of four
quarters counted back from the development period's start, ledger.lines.history_segments), the period again (the
control, which must reproduce the research run), the two-year holdout after it, or the forward segment after the holdout. A candidate
passes the closing rule (report.closing_rule; sharpe-closing-rule-20261220.zh.md, owner 2026-12-20) on the veto years
and on the holdout apart, and passes when both do: every whole veto year of SHORT_DAYS or more has a compound annual
return of at least 0 (a whole year the warm-up, the window's or the source's declared WARMUP, leaves shorter is shown
and judged on nothing, #3823, #5437); the holdout's deflated Sharpe with its prior trials reaches the holdout gate, and
one that cannot be computed leaves the holdout undecided. Annual return, MARK drawdown and the worst day are readings
only. A line whose test has no whole veto year is judged on the holdout alone. A part year (cut by the
run's coverage start, _whole_year), another segment shorter than SHORT_DAYS and a cut holdout are shown but read in no
summary: a holdout is cut (`cut`) when it ends before the planned holdout's end or, sooner, the day after
the market's latest complete day (market_days; 20261122-20, user 2026-11-22: a `line history` run on an
earlier market day replayed part of the holdout and that part alone decided). A segment `line history` replayed again after an invalid run has one cell, its latest
run; the earlier trials are named in the cell's `superseded`.

A verdict needs every reading it is defined on (20261114-12, user 2026-11-15): a whole veto year whose run is
invalid or missing, or (SHORT_DAYS or more) lacks its annual return, a part veto year without a passed run (20261120-01, user
2026-11-21: an audit failure in it is not left out), a control without a run (on a corrected image, a passed one), or a holdout without a countable
reading leaves the combined verdict undecided (None), and the summary's `missing` names each. A veto year the test
plans (ledger.lines.history_plan on the market's days, market_days: a segment with something left to trade) but
has not replayed yet is missing too (Gemini audit 2026-11-22: `line history --limit` or a failure leaves planned
segments without a trial, and the years present alone decided); a segment with nothing to trade is no reading,
nor is a veto year whose run the engine refused because no contract held the declared WARMUP in it (`untradable`,
#5437): a history too short or with a hole in the market's klines, as a hole in another required table (#5423), and
`line history` replays it once they are imported. A whole year of the line (from its start's coverage) that a participant's data does not cover whole, or an untradable one, is no reading
either, but the veto part names it in `uncovered`, so a verdict on fewer years than the line has says so. A
control that does not reproduce the research run voids the row: it has no summary. Once the test moved to a corrected
image (`line history --runtime`, #5317), every cell is a run there, and the control must both reproduce the research
run on that run's own image and pass on the corrected one.

`line history` replays every candidate's holdout first and the other segments only of those that may still pass (owner
2026-12-24: 「同意」, docs/plans/closing-holdout-first-20261224.zh.md). Which holdout fails is derived here on each read
(_failed), from the readings and the discount the verdict itself uses, once every candidate's holdout has a run; nothing
marks it. A segment such a candidate has no run of is `not_run` in its row, neither a reading nor missing: the holdout
alone fails the row, whose veto part stays undecided and whose control was not checked. Live takes
only a candidate whose verdict is decided and true (require_unfalsified, 20261120-05, user 2026-11-21), on a line
opened under this rule: a line opened before it (closing_rule.reread) is re-read for display and decides nothing.

A line's participants (ledger.lines.history_participants) are its sources with a passed research run. The test
replays and judges those whose run carries economic evidence now, the judgment `research status` reads
(report.candidates.assess_runs: a failed source review or a run without real activity takes a source out); the
others are named in `without_economic_evidence` with their reasons and no reading (20261114-13, user 2026-11-15).
The evidence is judged on read, so a source whose review fails after the test loses its row.

Picking a candidate by these readings is a choice among the line's candidates, so each holdout carries its
deflated Sharpe (measures.deflated_sharpe, the one formula `research status` also uses) with the participant count
as the number of trials and the variance of the participants' per-day holdout Sharpe ratios (3.7). Beside it,
`holdout_prior_trials` counts the searches that already looked at the holdout (roundtable 2026-11-12, 20261112-17):
counted trials (testing.counted_trials) of any purpose and line on the line's instruments whose trading window overlaps
the holdout (testing.overlapping_trials), leaving out the line's own history trials. Lines opened in one quarter share
a holdout, so another line's explore or closing replays count here; searches outside this ledger do not show. Each
holdout also carries its deflated Sharpe with those prior trials added to the participants as the number of trials
(`deflated_sharpe_with_prior_trials`, same variance; Claude under the user's delegation, 20261121-23), the one the
holdout gate reads. Both count every participant with economic evidence, also when the test of one participant
alone is read (`source`).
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


def _whole_year(row: dict) -> bool:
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


def _readings(conn: db.LedgerConnection, trial_ids: Iterable[int], holdouts: set[int]
              ) -> tuple[dict[int, dict], dict[int, list[tuple[int, float]]], dict[int, str | None], dict[int, datetime]]:
    """({measures, null_reasons}: MEASURES and the worst day (measures.worst_day) of each passed run, why each null, the trade-window daily returns (day, return)
    of each of the `holdouts` among them, each run's fingerprint hash, the start of its first instance, after the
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
            window = [value for ts, value, _ in facts["returns"] if facts["trade_start_ns"] <= ts < facts["trade_end_ns"]]
            found = {**{key: derived[key]["value"] for key in MEASURES}, "worst_day_return": measures.worst_day(window)}
            read[trial_id] = {"measures": found, "null_reasons": {key: derived[key]["null_reason"] if key in derived else
                              "NO_TRADE_DAY: no daily return in the trade window" for key in found if found[key] is None}}
            prints[trial_id] = reproduction.fingerprint_hash(facts["capture"])
            summary = problems.json_object(problems.sealed(facts["capture"], problems.SUMMARY)) or {}
            if instances := summary.get("trade_start_by_strategy"):
                starts[trial_id] = datetime(1970, 1, 1) + timedelta(microseconds=min(instances.values()) // 1000)
            if trial_id in holdouts:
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


def _holdout_trial(cells: Iterable[dict], returns: Mapping[int, list]) -> int | None:
    """The countable holdout run (_countable) a row's verdict reads, when its returns were read."""
    return next((cell["trial_id"] for cell in cells if _countable(cell) and cell["trial_id"] in returns), None)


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


def _failed(record: Mapping, holdouts: Mapping[str, dict | None],
            deflated: Mapping[str, tuple[float | None, float | None]]) -> set[str]:
    """The candidates (by source) whose own holdout fails its gate, so that no other segment can make them pass: a
    passed run over the whole planned holdout whose deflated Sharpe with prior trials (`deflated`, _discount) is under the
    gate. `holdouts` is each candidate's holdout trial (_latest). None while a candidate's holdout has no run, since the
    gate reads them all; none on a line whose verdicts decide nothing (closing_rule.reread). A gate that cannot be
    computed, an invalid run and a holdout cut short fail nobody."""
    if closing_rule.reread(record["created_at"]) or any(
            row is None or row["status"] is None for row in holdouts.values()):
        return set()
    held = datetime.combine(lines.holdout_end(date.fromisoformat(record["dev_end"])), time())
    return {sha for sha, row in holdouts.items() if row is not None and row["status"] == "passed"
            and row["trade_end"] >= held and closing_rule.holdout(deflated[sha][1]) is False}


def not_run(item: Mapping, failed: set[str]) -> bool:
    """Whether a segment of lines.history_plan stays without a run since its candidate's holdout failed (`failed`:
    _failed): neither `line history` replays it nor `line close` requires it."""
    return (item["window"] is not None and item["done"] is None and item["kind"] != "holdout"
            and item["source_sha256"] in failed)


def _read(measures: dict | None, short: bool = False) -> bool:
    """Whether a whole veto year has what the rule reads: a passed run, and unless `short` its annual return."""
    return measures is not None and (short or measures["annual_return"] is not None)


def _veto(cells: list[dict], planned: Iterable[str]) -> tuple[dict, list[str]]:
    """The whole veto years' counts, readings and verdict (an `untradable` one is none, _cell), and the years the
    verdict lacks (`veto YEAR`): the `planned`
    years (history_plan's veto segments with something to trade) without a history trial, whole years without a passed
    run or without an annual return, and part years without a passed run (an audit failure such as
    UNPROTECTED_POSITION, 20261120-01), which block only a passing verdict (#4072). A passed part year is not a year;
    a `short` whole year is shown and judged on nothing (#3823), but needs its passed run (#4096). Each whole year read
    of SHORT_DAYS or more carries `passes` (closing_rule.veto_year); the part fails on any year that does not.
    `whole_years` counts every whole veto year replayed, read or not; a year takes its first run with readings, so a
    trial left without a run does not hide its rerun."""
    years: dict[str, dict] = {}
    part: dict[str, bool] = {}
    for cell in cells:
        if cell.get("untradable"):
            continue
        if cell["kind"] == "veto" and cell["whole_year"] and years.get(cell["label"], {}).get("measures") is None:
            years[cell["label"]] = cell
        elif cell["kind"] == "veto" and not cell["whole_year"]:
            part[cell["label"]] = part.get(cell["label"], False) or cell["status"] == "passed"
    read = [cell for cell in years.values() if cell.get("measures") is not None]
    for cell in read:
        cell["passes"] = None if cell["short"] else closing_rule.veto_year(cell["measures"]["annual_return"])
    annual = [cell["measures"]["annual_return"] for cell in read
              if not cell["short"] and cell["measures"]["annual_return"] is not None]
    drawdown = [cell["measures"]["mark_max_drawdown"] for cell in read if cell["measures"]["mark_max_drawdown"] is not None]
    days = [cell["measures"].get("worst_day_return") for cell in read if cell["measures"].get("worst_day_return") is not None]
    replayed = {cell["label"] for cell in cells if cell["kind"] == "veto"}
    unread = [*(f"veto {year}" for year, cell in years.items() if not _read(cell.get("measures"), cell["short"])),
              *(f"veto {year}" for year in set(planned) - replayed)]
    missing = sorted([*unread, *(f"veto {year}" for year, passed in part.items() if not passed)])
    losing = sum(cell["passes"] is False for cell in read)
    found = {"whole_years": len(years), "profitable_years": sum(value > 0 for value in annual), "losing_years": losing,
             "median_annual_return": statistics.median(annual) if annual else None,
             "worst_annual_return": min(annual) if annual else None,
             "worst_mark_max_drawdown": max(drawdown) if drawdown else None,
             "worst_day_return": min(days) if days else None}
    passes = None if not years else False if losing else None if unread or missing else True
    found["passes"] = passes
    return found, missing


def _countable(cell: dict) -> bool:
    """A holdout cell a summary reads: SHORT_DAYS or more and not cut (_cell)."""
    return cell["kind"] == "holdout" and not cell["short"] and not cell.get("cut", False)


def _holdout(cells: list[dict], deflated: tuple[float | None, float | None]) -> tuple[dict, list[str]]:
    """The holdout's readings and verdict (closing_rule.holdout on `deflated`'s second, the deflated Sharpe with its
    prior trials), and what the verdict lacks: `holdout` without a passed holdout run of SHORT_DAYS or more that is not
    cut (_countable), `holdout deflated Sharpe` when it has one but that deflated Sharpe cannot be computed (fewer than
    two participants' holdouts with returns, or the earlier searches not read)."""
    judged = next((cell for cell in cells if _countable(cell) and "measures" in cell), {})
    measures = judged.get("measures")
    passes = closing_rule.holdout(deflated[1]) if measures is not None else None
    found = {"annual_return": measures["annual_return"] if measures else None,
             "mark_max_drawdown": measures["mark_max_drawdown"] if measures else None,
             "worst_day_return": measures.get("worst_day_return") if measures else None,
             "deflated_sharpe": deflated[0], "deflated_sharpe_with_prior_trials": deflated[1], "passes": passes}
    if judged:
        judged["passes"] = passes
    return found, ["holdout"] if measures is None else ["holdout deflated Sharpe"] if passes is None else []


def _summary(cells: list[dict], deflated: tuple[float | None, float | None], control: bool, planned: Iterable[str],
             uncovered: Iterable[str] = (), skipped: Iterable[str] = ()) -> dict:
    """The veto and holdout verdicts and the combined one (`planned`: the veto years the test plans, _veto;
    `deflated`: the holdout's two deflated Sharpe ratios, _discount).
    `missing` names what the combined verdict lacks, in the order veto years, `control` (no control run, or on a corrected
    image no passed one: `control` False), then the holdout's (_holdout). The combination is a three-valued `and` (#3895, owner
    2026-11-29): with a reading missing, a part decided failing still decides it (passes False,
    judged_on that part: `veto`, `holdout` or both), since no missing reading can change that; but not without a
    control run, which may yet void the row (line_history); otherwise it is undecided (passes and judged_on
    None). With nothing missing `judged_on` names what it read: both, or the
    holdout alone when the test has no whole veto year. The veto part names its `uncovered` years:
    whole years of the line its participant's data did not cover (history_plan) or left untradable, so read in no
    verdict of it. The segments `skipped` since the holdout failed (not_run, by label) are not missing, and that failure
    decides without them, the control included; the veto part is still undecided without its years."""
    skipped = {label for label in skipped if label != "forward"}  # no verdict reads a forward segment
    unchecked = any(label.startswith("development") for label in skipped)
    (veto, years), (holdout, held) = _veto(cells, planned), _holdout(cells, deflated)
    veto["uncovered"] = sorted({*uncovered, *(
        cell["label"] for cell in cells if cell.get("untradable") and cell["whole_year"])})
    missing = [*(year for year in years if year.removeprefix("veto ") not in skipped),
               *([] if control or unchecked else ["control"]), *held]
    failing = [name for name, part in (("veto", veto), ("holdout", holdout)) if part["passes"] is False]
    if failing and (skipped or missing and control):
        passes, judged = False, " and ".join(failing)
    elif missing:
        passes, judged = None, None
    elif veto["whole_years"] == 0:
        passes, judged = holdout["passes"], "holdout"
    else:
        passes, judged = veto["passes"] and holdout["passes"], "veto and holdout"
    return {"veto": veto, "holdout": holdout, "passes": passes, "judged_on": judged, "missing": missing}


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
    trial on none) and purpose; None before the line's first research trial."""
    instruments = testing.line_instruments(conn, line_id)
    if instruments is None:
        return None
    found = [trial["trial_id"] for trial in testing.overlapping_trials(counted, instruments, dev_end, end)
             if trial["trial_id"] not in own]
    groups: dict[tuple, int] = {}
    for name, purpose in conn.rows_in("SELECT l.name, t.purpose FROM trial t LEFT JOIN research_line l "
                                      "ON l.line_id = t.line_id WHERE t.trial_id IN ()", found):
        groups[(name, purpose)] = groups.get((name, purpose), 0) + 1
    return {"trials": len(found), "instruments": sorted(instruments),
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
    """(the line's history trials, the image its test moved to or None, the kind of a trial's segment (_kind), each
    candidate of `every`'s latest trial per segment (_latest))."""
    dev_start, dev_end = lines.dev_window(record)
    held = datetime.combine(lines.holdout_end(dev_end.date()), time())
    found = lines.history_trials(conn, record["line_id"])
    image = lines.closing_image(conn, record["line_id"])

    def kind(row: dict) -> str:
        return _kind(row, dev_start, dev_end, held)
    return found, image, kind, {item["source_sha256"]: _latest(
        [row for row in found if row["source_sha256"] == item["source_sha256"]], kind, image) for item in every}


def _gate(conn: db.LedgerConnection, record: Mapping, trials: tuple, readings: Mapping[int, dict],
          returns: Mapping[int, list[tuple[int, float]]], after_last: date, counted: list[dict] | None) -> tuple:
    """The holdout gate over every candidate's countable holdout run (`trials`: _trials_of; their `readings` and
    `returns`: _readings): (each one's deflated Sharpes and the `discount`, _discount; the holdout's prior trials,
    _prior_trials; the candidates that fail, _failed)."""
    found, _, kind, segments = trials
    dev_end = lines.dev_window(record)[1]
    held = datetime.combine(lines.holdout_end(dev_end.date()), time())
    until = min(held, datetime.combine(after_last, time()))
    holdouts = {sha: next((row for row in own if kind(row) == "holdout"), None) for sha, own in segments.items()}
    daily = {trial: [value for _, value in dated] for trial, dated in returns.items()}
    prior = None if counted is None else _prior_trials(
        conn, record["line_id"], dev_end, held, {row["trial_id"] for row in found}, counted)
    deflated, discount = _discount(
        {sha: None if row is None else _holdout_trial([_cell(row, "holdout", readings, until)], daily)
         for sha, row in holdouts.items()}, daily, None if prior is None else prior["trials"])
    return deflated, discount, prior, _failed(record, holdouts, deflated)


def failed_holdouts(conn: db.LedgerConnection, line_id: int, days: tuple[date, date, Mapping]) -> set[str]:
    """The candidates of a line's closing history test whose holdout fails its gate now (_failed), as line_history
    reads them on `days` (market_days), from their holdout runs alone: the ones `line history` replays no further and
    `line close` takes without the rest (not_run)."""
    record = lines.read_line(conn, line_id)
    trials = _trials_of(conn, record, qualified(conn, line_id))
    _, _, kind, segments = trials
    if not segments or any(not any(kind(row) == "holdout" and row["status"] is not None for row in own)
                           for own in segments.values()):
        return set()  # _failed's own rule, before any run is read
    passed = {row["trial_id"] for own in segments.values() for row in own
              if kind(row) == "holdout" and row["status"] == "passed"}
    readings, returns, _, _ = _readings(conn, passed, passed)
    return _gate(conn, record, trials, readings, returns, days[1], testing.counted_trials(conn)["counted"])[3]


def not_needed(conn: db.LedgerConnection, line_id: int, days: tuple[date, date, Mapping], left: list[dict]) -> list[dict]:
    """Of the segments `left` without a run (of lines.history_plan), those `line close` takes without one (not_run)."""
    if any(item["kind"] == "holdout" for item in left):
        return []  # a holdout is missing, so none is judged yet
    failed = failed_holdouts(conn, line_id, days)
    return [item for item in left if not_run(item, failed)]


def line_history(conn: db.LedgerConnection, line: str | int, counted: list[dict] | None, checker: Mapping,
                 records: list, days: tuple[date, date, Mapping], source: str | None = None) -> dict:
    """One line's closing history test: its candidates (candidates) with their history cells and summaries,
    ordered by development-period Sharpe, and the participants without economic evidence; whether the line is a
    display-only re-read (`reread`, closing_rule.reread), its research trial count and the earlier searches of its
    holdout among `counted` (testing.counted_trials' counted trials; None: not read, `holdout_prior_trials` None, and
    no holdout is decided). `days` (market_days) are the market days the test is planned on. With `source`, the test
    of that participant alone: its row's cells and summary are the whole test's, since each participant's plan,
    segments, readings and control are its own, and of the others only their countable holdout runs are read, for the
    holdout `discount` they share (what decision reads, without loading every other participant's runs: #4911)."""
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
    readings, returns, prints, starts = _readings(conn, [*researched, *(row["trial_id"] for row in passed)],
                                                  {row["trial_id"] for row in passed if kind(row) == "holdout"})
    prints.update(_fingerprints(conn, [control["trial_id"] for control in controls.values()
                                       if control is not None and control["status"] is not None
                                       and control["trial_id"] not in prints]))
    deflated, discount, prior, failed = _gate(conn, record, trials, readings, returns, days[1], counted)
    planned: dict[str, list[str]] = {}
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
            planned.setdefault(item["source_sha256"], []).append(item["label"])
        if item["uncovered"]:
            uncovered.setdefault(item["source_sha256"], []).append(item["label"])
    for participant in kept:
        own, control = segments[participant["source_sha256"]], controls[participant["source_sha256"]]
        cells = [{**_cell(row, kind(row), readings, holdout_until, starts), "superseded": row["superseded"]} for row in own]
        for cell, row in zip(cells, own, strict=True):
            if cell["kind"] == "holdout" and row["trial_id"] in returns:
                cell["years"] = _years(returns[row["trial_id"]], row["trade_start"])
        development = _cell(researched[participant["trial_id"]], "development", readings)
        reproduces = _control_reproduces(prints, control, participant["trial_id"])
        rows.append({"source_sha256": participant["source_sha256"], "candidate": participant["candidate"],
                     "run": participant["trial_id"],
                     "development": development, "cells": cells, "control_reproduces": reproduces,
                     "not_run": skipped.get(participant["source_sha256"], []),
                     "summary": None if reproduces is False else _summary(
                         cells, deflated[participant["source_sha256"]], reproduces is True and any(
                             cell["kind"] == "control" and (image is None or cell["status"] == "passed") for cell in cells),
                         planned.get(participant["source_sha256"], ()),
                         uncovered.get(participant["source_sha256"], []),
                         skipped.get(participant["source_sha256"], ()))})
    rows.sort(key=lambda row: (row["development"]["measures"]["sharpe_365"] is None,
                               -(row["development"]["measures"]["sharpe_365"] or 0), row["run"]))
    research = conn.one("SELECT COUNT(*) AS n FROM trial WHERE purpose = 'research' AND line_id = %s",
                        (record["line_id"],))
    return {"line": record["name"], "closed": record["closed"], "reread": closing_rule.reread(record["created_at"]),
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
    longer judges, `opened before the closing rule` for a line whose verdicts are a display-only re-read
    (closing_rule.reread); or, when no line has a history trial of it, `line history` (it decides only a participant
    of an open line, lines.history_participants)."""
    undecided: list[str] = []
    passed = None
    for found in tested:
        if found["reread"]:
            undecided.append(f"{found['line']}: opened before the closing rule")
            continue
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
                                            f"closing history test (judged on the {found['judged_on']})",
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
    has tells whether its holdout failed once one stays `not_run`, so such a line shows no cell, veto part or control."""
    shown = []
    for line in found["lines"]:
        if any(row["not_run"] for row in line["rows"]):
            shown.append({**line, "discount": None, "next_actions": [], "withheld": sorted(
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


def research_history(ledger, market: Callable[[], dict], at: str | None = None, line: str | None = None) -> dict:
    """`research history`: the closing history test of `line`, or of every line with history trials, planned on the
    days of the market `market()` names, resolved only when a line is named or has history trials."""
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
            found = [line_history(conn, name, counted, checker, records, days) for name in named]
    return {"ledger_commit": commit, "short_days": SHORT_DAYS, "lines": found}
