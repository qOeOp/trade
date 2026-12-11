"""The closing history test read back (`report.history`).

Every number comes from the sealed history runs (`line history`) and is derived on read; nothing is
stored. A row is a participant of a line's test, a cell one of its history runs: a veto segment (a year of four
quarters counted back from the development period's start, ledger.lines.history_segments), the period again (the control, which must reproduce the research run), the
two-year holdout after it, or the forward segment after the holdout. The test can only falsify a candidate, never
accept one (research-acceptance-without-user-targets-20261212.zh.md section 4, owner 2026-12-12): a weak filter that
stops what clearly broke, since telling a real edge from a lucky one is the job of the development and forward gates.
A candidate is falsified when either rule holds (_falsification):

1. Sharpe: the one-sided 1 - ALPHA upper bound of the annualised Sharpe ratio of the daily returns of every whole
   veto year and the countable holdout, pooled, is below zero (circular block bootstrap, BLOCK_DAYS, RESAMPLES, SEED).
2. Drawdown surprise: a whole veto year's or the holdout's daily-close maximum drawdown exceeds the SURPRISE quantile
   of the maximum drawdowns of paths of its length block bootstrapped from the candidate's development-run daily
   returns, demeaned (the selection lifted their mean, which would understate the drawdowns).

Each verdict carries the rate at which it falsifies a candidate wrongly, at most, and the power of rule 1 over the
pooled days (normal approximation): the chance a strategy with a true annual Sharpe ratio of 1, and of 0, is
falsified. A candidate designed after its holdout was seen is barely tested by it. A line whose test has no whole veto
year is judged on the holdout alone. A part year (cut by the run's coverage start, _whole_year), another segment
shorter than SHORT_DAYS and a cut holdout are shown but read in no summary: a holdout is cut (`cut`) when it ends
before the planned holdout's end or, sooner, the day after the market's latest complete day (market_days; 20261122-20,
user 2026-11-22: a `line history` run on an earlier market day replayed part of the holdout and that part alone
decided). A segment `line history` replayed again after an invalid run has one cell, its latest run; the earlier trials
are named in the cell's `superseded`. Each summary also carries the worst mark drawdown observed in the development
run and every passed history run, which the risk budget reads.

A verdict needs every reading it is defined on (20261114-12, user 2026-11-15): a whole veto year whose run is
invalid or missing, or has no daily returns, a part veto year without a passed run (20261120-01, user
2026-11-21: an audit failure in it is not left out), a control without a run, or a holdout without a countable
reading leaves the combined verdict undecided, and the summary's `missing` names each; so does a rule that cannot
read: no Sharpe bound on the pooled series (flat, as a candidate that never traded, or short) or no drawdown limit
(a development run too short to draw paths from). A veto year the test
plans (ledger.lines.history_plan on the market's days, market_days: a segment with something left to trade) but
has not replayed yet is missing too (Gemini audit 2026-11-22: `line history --limit` or a failure leaves planned
segments without a trial, and the years present alone decided); a segment with nothing to trade is no reading. A
whole year of the line (from its start's coverage) that a participant's data does not cover whole is no reading
either, but the veto part names it in `uncovered`, so a verdict on fewer years than the line has says so. A
control that does not reproduce the research run voids the row: it has no summary. A validation registration and
Live take only a candidate whose verdict is decided and unfalsified (require_unfalsified, 20261120-05, user
2026-11-21).

A line's participants (ledger.lines.history_participants) are its sources with a passed research run. The test
replays and judges those whose run carries economic evidence now, the judgment `research status` reads
(report.candidates.assess_runs: a failed source review or a run without real activity takes a source out); the
others are named in `without_economic_evidence` with their reasons and no reading (20261114-13, user 2026-11-15).
The evidence is judged on read, so a source whose review fails after the test loses its row.

Picking a candidate by these readings is a choice among the line's candidates, so each holdout carries its
deflated Sharpe (measures.deflated_sharpe, the one formula `research status` also uses) with the participant count
as the number of trials and the variance of the participants' per-day holdout Sharpe ratios (3.7). Beside it,
`holdout_prior_trials` counts the searches that already looked at the holdout (roundtable 2026-11-12, 20261112-17):
counted trials (status.counted_trials) of any purpose and line on the line's instruments whose trading window overlaps
the holdout (status.overlapping_trials), leaving out the line's own history trials. Lines opened in one quarter share
a holdout, so another line's explore or closing replays count here; searches outside this ledger do not show. Each
holdout also carries its deflated Sharpe with those prior trials added to the participants as the number of trials
(`deflated_sharpe_with_prior_trials`, same variance; Claude under the user's delegation, 20261121-23).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
import statistics
from statistics import NormalDist

from collections.abc import Callable, Iterable, Mapping, Sequence

import numpy as np

from ledger import db, execution, lines, metrics
from registration import availability, precheck, reproduction, seams as registration_seams
from report import candidates as report_candidates, comparison, measures, status
from shared.errors import Refusal
from shared.refusals import refuse


SHORT_DAYS = 90  # about three months
MEASURES = ("annual_return", "mark_max_drawdown", "sharpe_365", "cycles", "plan_win_rate")
# The falsification rules' design (_falsification), fixed by the product so any reader gets the same numbers.
BLOCK_DAYS = 10
RESAMPLES = 1999
SEED = 20261212
ALPHA = 0.05  # rule 1: the one-sided Sharpe upper bound's level
SURPRISE = 0.99  # rule 2: the quantile of the development paths' drawdowns a segment must exceed
LIMITATION = ("A weak filter: it falsifies only what clearly broke and never accepts a candidate. It barely tests a "
              "candidate designed after its holdout was seen.")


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


def _latest(rows: list[dict], kind) -> list[dict]:
    """Each segment's latest history trial with a run (`rows` in trial order; a segment by its kind and, for a veto
    segment, its year), else its latest trial: a rerun of an invalid segment (`line history`) supersedes it. Each
    carries `superseded`, the segment's other history trials, which stay in the ledger."""
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        found = kind(row)
        groups.setdefault((found, _veto_year(row) if found == "veto" else None), []).append(row)
    chosen = []
    for group in groups.values():
        pick = ([row for row in group if row["status"] is not None] or group)[-1]
        chosen.append({**pick, "superseded": [row["trial_id"] for row in group if row is not pick]})
    return sorted(chosen, key=lambda row: row["trial_id"])


def _readings(conn: db.LedgerConnection, trial_ids: Iterable[int]
              ) -> tuple[dict[int, dict], dict[int, list[float]], dict[int, str | None]]:
    """(MEASURES of each passed run, its trade-window daily returns, its fingerprint hash), by trial. Every captured
    byte is read and hash checked; a run load_run refuses raises its refusal."""
    ids = sorted(set(trial_ids))
    read, returns, prints = {}, {}, {}
    for at in range(0, len(ids), report_candidates.CAPTURES_CHUNK):
        for trial_id, loaded in metrics.load_runs(conn, ids[at:at + report_candidates.CAPTURES_CHUNK]).items():
            if isinstance(loaded, Refusal):
                raise loaded
            facts = measures.facts_of(loaded)
            derived = measures.derive_measures(facts, wanted=MEASURES)
            read[trial_id] = {key: derived[key]["value"] for key in MEASURES}
            prints[trial_id] = reproduction.fingerprint_hash(facts["capture"])
            returns[trial_id] = [value for ts, value, _ in facts["returns"]
                                 if facts["trade_start_ns"] <= ts < facts["trade_end_ns"]]
    return read, returns, prints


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


def _cell(row: dict, kind: str, readings: Mapping[int, dict], holdout_until: datetime | None = None) -> dict:
    """One history run's cell with its `readings` (_readings) when it passed. A holdout is `cut` when it ends before
    `holdout_until` (the planned holdout's end, or the market's end when sooner)."""
    cell = {"trial_id": row["trial_id"], "kind": kind, "label": _veto_year(row) if kind == "veto" else kind, "trade_start": row["trade_start"].isoformat(), "trade_end": row["trade_end"].isoformat(),
            "status": row["status"], "whole_year": kind == "veto" and _whole_year(row),
            "short": (row["trade_end"] - row["trade_start"]).days < SHORT_DAYS,
            "cut": kind == "holdout" and holdout_until is not None and row["trade_end"] < holdout_until}
    if row["status"] == "passed":
        cell["measures"] = readings[row["trial_id"]]
    return cell


def _discount(rows: list[dict], returns: dict[int, list[float]], prior: int | None) -> dict:
    """The holdout deflated Sharpe of each row (in its summary's holdout) at the participant count, and
    (`deflated_sharpe_with_prior_trials`) at the participant count plus the `prior` trials that already looked at the
    holdout (None when not read), both with the sample variance of the participants' per-day holdout Sharpe ratios;
    the line's `discount` says the counts and the variance."""
    holdout = {row["run"]: next((cell["trial_id"] for cell in row["cells"] if _countable(cell)
                                 and cell["trial_id"] in returns), None) for row in rows}
    daily = [sharpe / math.sqrt(365) for trial in holdout.values() if trial is not None
             for sharpe in [measures.sharpe_365(returns[trial])] if sharpe is not None]
    variance = statistics.variance(daily) if len(daily) > 1 else None
    for row in rows:
        if row["summary"] is not None:
            trial = holdout[row["run"]]
            holdout_ = row["summary"]["holdout"]
            holdout_["deflated_sharpe"] = (
                measures.deflated_sharpe(returns[trial], len(rows), variance) if trial is not None else None)
            holdout_["deflated_sharpe_with_prior_trials"] = (
                measures.deflated_sharpe(returns[trial], len(rows) + prior, variance)
                if trial is not None and prior is not None else None)
    return {"trials": len(rows), "trials_with_prior": None if prior is None else len(rows) + prior,
            "holdouts_with_returns": len(daily), "daily_sharpe_variance": variance}


def sharpe_upper(returns: Sequence[float]) -> float | None:
    """The one-sided 1 - ALPHA upper bound of the annualised Sharpe ratio (measures.sharpe_365) of daily `returns`:
    the 1 - ALPHA quantile of the ratios of RESAMPLES circular block resamples (BLOCK_DAYS, SEED; a flat resample reads
    zero). None for fewer than two blocks of days or a flat series."""
    values = np.asarray(returns, dtype=float)
    if len(values) < 2 * BLOCK_DAYS or np.ptp(values) == 0:
        return None
    sample = values[comparison.block_indices(np.random.default_rng(SEED), len(values), BLOCK_DAYS, RESAMPLES)]
    spread = sample.std(axis=1, ddof=1)
    ratio = np.divide(sample.mean(axis=1), spread, out=np.zeros(RESAMPLES), where=spread > 0)
    return float(np.quantile(ratio * math.sqrt(365), 1 - ALPHA))


def _steady(returns: Sequence[float]) -> float | None:
    """The one daily return of a series of two blocks of days or more that never varies, when it is not zero: a
    steady gain or loss has no spread to bound its Sharpe ratio by (sharpe_upper None), but its sign decides the
    Sharpe rule. None otherwise (a varying, short or all-zero series)."""
    values = np.asarray(returns, dtype=float)
    return float(values[0]) if len(values) >= 2 * BLOCK_DAYS and np.ptp(values) == 0 and values[0] != 0 else None


def drawdown_limit(development: Sequence[float], days: int) -> float | None:
    """The SURPRISE quantile of the daily-close maximum drawdowns (comparison.max_drawdown) of RESAMPLES paths of
    `days` days, circular blocks (BLOCK_DAYS) drawn from the `development` daily returns less their mean, on a stream
    seeded by (SEED, days). None for a development run of fewer than two blocks of days or an empty segment."""
    values = np.asarray(development, dtype=float)
    if len(values) < 2 * BLOCK_DAYS or days < 1:
        return None
    paths = (values - values.mean())[comparison.block_indices(
        np.random.default_rng([SEED, days]), len(values), BLOCK_DAYS, RESAMPLES, days)]
    return float(np.quantile(comparison.max_drawdown(paths), SURPRISE))


def power(days: int) -> dict:
    """The chance the Sharpe rule falsifies a strategy whose true annual Sharpe ratio is 1, and 0, over `days`
    pooled days, by the normal approximation of the annualised Sharpe estimate (standard error sqrt(365 / days); no
    autocorrelation or fat tails)."""
    normal = NormalDist()
    edge = normal.inv_cdf(1 - ALPHA)
    return {"days": days, "sharpe_1": normal.cdf(-edge - math.sqrt(days / 365)), "sharpe_0": normal.cdf(-edge),
            "method": "normal approximation"}


def _falsification(segments: list[tuple[str, list[float]]], development: Sequence[float], whole: bool) -> dict:
    """Both rules on the read `segments` ((label, daily returns): whole veto years and the countable holdout): each
    segment's daily-close drawdown against its drawdown_limit (`surprise` when above) and, when the readings are
    `whole` (nothing missing), the Sharpe upper bound of the pooled days and its power (else None: a missing segment
    could move it); a steady loss (_steady) falsifies by the Sharpe rule too. `falsified_by` names the rules that hold; `false_falsification_at_most` bounds the chance a
    candidate is falsified wrongly: ALPHA for the Sharpe rule plus 1 - SURPRISE per segment for the drawdown rule (a
    union bound)."""
    drawdowns = []
    for label, values in segments:
        limit = drawdown_limit(development, len(values))
        drawn = float(comparison.max_drawdown(np.asarray(values, dtype=float)))
        drawdowns.append({"segment": label, "days": len(values), "drawdown": drawn, "limit": limit,
                          "surprise": limit is not None and drawn > limit})
    pooled = [value for _, values in segments for value in values]
    upper = sharpe_upper(pooled) if whole else None
    steady = _steady(pooled) if whole else None
    return {"sharpe_upper": upper, "days": len(pooled) if whole else None,
            "power": power(len(pooled)) if whole and pooled else None, "drawdowns": drawdowns,
            "falsified_by": [*(["sharpe"] if (upper is not None and upper < 0) or (steady or 0) < 0 else []),
                             *(f"drawdown {item['segment']}" for item in drawdowns if item["surprise"])],
            "false_falsification_at_most": min(1.0, ALPHA + len(drawdowns) * (1 - SURPRISE))}


def _read(cell: dict | None, returns: Mapping[int, list[float]]) -> bool:
    """Whether a cell is a passed run with daily returns, what the rules read."""
    return cell is not None and cell.get("measures") is not None and bool(returns.get(cell["trial_id"]))


def _veto(cells: list[dict], returns: Mapping[int, list[float]], planned: Iterable[str]
          ) -> tuple[dict, list[dict], list[str]]:
    """The whole veto years' counts and readings, the cells read (a whole year's first passed run with daily
    returns), and the years the verdict lacks (`veto YEAR`): the `planned` years (history_plan's veto segments with
    something to trade) without a history trial, whole years without a passed run with daily returns, and part years
    without a passed run (an audit failure such as UNPROTECTED_POSITION, 20261120-01), which block an unfalsified
    verdict (#4072). A passed part year is not a year. `whole_years` counts every whole veto year replayed, read or
    not; a year takes its first run with readings, so a trial left without a run does not hide its rerun. A `short`
    whole year (one the warm-up leaves under SHORT_DAYS, #3823) adds no annual return to the counts."""
    years: dict[str, dict] = {}
    part: dict[str, bool] = {}
    for cell in cells:
        if cell["kind"] == "veto" and cell["whole_year"] and not _read(years.get(cell["label"]), returns):
            years[cell["label"]] = cell
        elif cell["kind"] == "veto" and not cell["whole_year"]:
            part[cell["label"]] = part.get(cell["label"], False) or cell["status"] == "passed"
    read = [cell for cell in years.values() if _read(cell, returns)]
    annual = [cell["measures"]["annual_return"] for cell in read
              if not cell["short"] and cell["measures"]["annual_return"] is not None]
    drawdown = [cell["measures"]["mark_max_drawdown"] for cell in read if cell["measures"]["mark_max_drawdown"] is not None]
    replayed = {cell["label"] for cell in cells if cell["kind"] == "veto"}
    missing = sorted([*(f"veto {year}" for year, cell in years.items() if not _read(cell, returns)),
                      *(f"veto {year}" for year in set(planned) - replayed),
                      *(f"veto {year}" for year, passed in part.items() if not passed)])
    found = {"whole_years": len(years), "profitable_years": sum(value > 0 for value in annual),
             "median_annual_return": statistics.median(annual) if annual else None,
             "worst_annual_return": min(annual) if annual else None,
             "worst_mark_max_drawdown": max(drawdown) if drawdown else None}
    return found, read, missing


def _countable(cell: dict) -> bool:
    """A holdout cell a summary reads: SHORT_DAYS or more and not cut (_cell)."""
    return cell["kind"] == "holdout" and not cell["short"] and not cell.get("cut", False)


def _holdout(cells: list[dict], returns: Mapping[int, list[float]]) -> tuple[dict, dict | None, list[str]]:
    """The holdout's readings, its cell read, and `holdout` when the verdict lacks it: no passed holdout run of
    SHORT_DAYS or more that is not cut (_countable) with daily returns."""
    cell = next((cell for cell in cells if _countable(cell) and _read(cell, returns)), None)
    found = {"annual_return": cell["measures"]["annual_return"] if cell else None,
             "mark_max_drawdown": cell["measures"]["mark_max_drawdown"] if cell else None}
    return found, cell, [] if cell is not None else ["holdout"]


def _summary(cells: list[dict], returns: Mapping[int, list[float]], development: dict, control: bool,
             planned: Iterable[str], uncovered: Iterable[str] = ()) -> dict:
    """The falsification readings and the verdict (`planned`: the veto years the test plans, _veto; `development`:
    the research run's cell, whose daily returns the drawdown rule draws from). `missing` names what the verdict
    lacks, in the order veto years, `control` (no control run: `control` False), `holdout`, then the rules that could
    not read: `sharpe` (with every segment read, no bound: an all-zero or short pooled series, such as a candidate
    that never traded outside development; a steady gain or loss is read by its sign, _steady) and `development` (no drawdown limit: a development run of fewer than two
    blocks of daily returns); a rule that cannot read never leaves a candidate unfalsified. `state` is `falsified`,
    `unfalsified` or `undecided`, a three-valued `or` of the rules (#3895, owner 2026-11-29): with a reading missing,
    a drawdown surprise on a segment read still falsifies (judged_on the parts it was found in: `veto`, `holdout` or
    both), since no missing reading can undo it; but not without a control run, which may yet void the row
    (line_history), and never by the Sharpe rule, which a missing segment could move; otherwise it is undecided
    (judged_on None). With nothing missing `judged_on` names what it read: both, or the holdout alone when the test
    has no whole veto year. The veto part names its `uncovered` years (history_plan): whole years of the line its
    participant's data did not cover, so read in no verdict of it. `worst_mark_max_drawdown` is the largest mark
    drawdown of the development run and every passed history run (the risk budget's floor)."""
    (veto, years, lacks), (holdout, held, unheld) = _veto(cells, returns, planned), _holdout(cells, returns)
    veto["uncovered"] = sorted(uncovered)
    missing = [*lacks, *([] if control else ["control"]), *unheld]
    segments = [*((f"veto {cell['label']}", returns[cell["trial_id"]]) for cell in years),
                *([("holdout", returns[held["trial_id"]])] if held is not None else [])]
    found = _falsification(segments, returns.get(development["trial_id"], []), not missing)
    pooled = [value for _, values in segments for value in values]
    missing += [*(["sharpe"] if not missing and found["sharpe_upper"] is None and _steady(pooled) is None else []),
                *(["development"] if any(item["limit"] is None for item in found["drawdowns"]) else [])]
    surprised = [part for part in ("veto", "holdout")
                 if any(item["surprise"] and item["segment"].startswith(part) for item in found["drawdowns"])]
    if missing and surprised and control:
        state, judged = "falsified", " and ".join(surprised)
    elif missing:
        state, judged = "undecided", None
    else:
        state = "falsified" if found["falsified_by"] else "unfalsified"
        judged = "holdout" if veto["whole_years"] == 0 else "veto and holdout"
    drawn = [cell["measures"]["mark_max_drawdown"] for cell in (development, *cells)
             if "measures" in cell and cell["measures"]["mark_max_drawdown"] is not None]
    return {"veto": veto, "holdout": holdout, "falsification": found, "state": state, "judged_on": judged,
            "missing": missing, "worst_mark_max_drawdown": max(drawn) if drawn else None}


def _control_reproduces(prints: Mapping[int, str | None], control: dict | None, run_id: int) -> bool | None:
    """The control's whole fingerprint equals the research run's (both on the run's image), from their hashes; None
    without a control run (no control trial, or one an interrupted test left without a run: #3761)."""
    if control is None or control["status"] is None:
        return None
    mine = prints[control["trial_id"]]
    return mine is not None and mine == prints[run_id]


def _prior_trials(conn: db.LedgerConnection, line_id: int, dev_end: datetime, end: datetime, own: set[int],
                  counted: list[dict]) -> dict | None:
    """`holdout_prior_trials`: the counted trials on the line's instruments (status.line_instruments) whose trading
    window overlaps [dev_end, end), the holdout, the line's own history trials (`own`) left out, by line (null for a
    trial on none) and purpose; None before the line's first research trial."""
    instruments = status.line_instruments(conn, line_id)
    if instruments is None:
        return None
    found = [trial["trial_id"] for trial in status.overlapping_trials(counted, instruments, dev_end, end)
             if trial["trial_id"] not in own]
    groups: dict[tuple, int] = {}
    for name, purpose in conn.rows_in("SELECT l.name, t.purpose FROM trial t LEFT JOIN research_line l "
                                      "ON l.line_id = t.line_id WHERE t.trial_id IN ()", found):
        groups[(name, purpose)] = groups.get((name, purpose), 0) + 1
    return {"trials": len(found), "instruments": sorted(instruments),
            "by_line": [{"line": name, "purpose": purpose, "trials": n} for (name, purpose), n in
                        sorted(groups.items(), key=lambda item: (item[0][0] is None, item[0]))]}


def candidates(conn: db.LedgerConnection, line_id: int, checker: Mapping | None = None,
               records: list | None = None, source: str | None = None) -> tuple[list[dict], list[dict]]:
    """A line's history participants (lines.history_participants) by the economic evidence of the research run each
    is replayed from, judged now as `research status` judges it (report.candidates.assess_runs): those with it, the
    candidates the test replays and judges, and those without, as {source_sha256, candidate (ID@N), run, reasons}.
    `checker` (availability.check_identity) and `records` (precheck.review_records) are what a caller reading
    several lines reads once. With `source`, only that participant (each is judged on its own run alone)."""
    participants = [item for item in lines.history_participants(conn, line_id)
                    if source is None or item["source_sha256"] == source]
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


def line_history(conn: db.LedgerConnection, line: str | int, counted: list[dict] | None, checker: Mapping,
                 records: list, days: tuple[date, date, Mapping], source: str | None = None) -> dict:
    """One line's closing history test: its candidates (candidates) with their history cells and summaries,
    ordered by development-period Sharpe, and the participants without economic evidence; its research trial count
    and the earlier searches of its holdout among `counted` (status.counted_trials' counted trials; None: not read,
    `holdout_prior_trials` None). `days` (market_days) are the market days the test is planned on. With `source`, the
    test of that participant alone: its row's cells and summary are the whole test's, since each participant's plan,
    segments, readings and control are its own; only the `discount` then counts it alone (what decision reads, without
    loading every other participant's runs: #4911)."""
    record = lines.read_line(conn, line)
    dev_start, dev_end = lines.dev_window(record)
    held = datetime.combine(lines.holdout_end(dev_end.date()), time())
    holdout_until = min(held, datetime.combine(days[1], time()))
    found = lines.history_trials(conn, record["line_id"])
    rows: list[dict] = []
    kept, without = candidates(conn, record["line_id"], checker, records, source)
    planned: dict[str, list[str]] = {}
    uncovered: dict[str, list[str]] = {}
    for item in lines.history_plan(conn, record["line_id"], *days, kept):
        if item["kind"] == "veto" and item["window"] is not None:
            planned.setdefault(item["source_sha256"], []).append(item["label"])
        if item["uncovered"]:
            uncovered.setdefault(item["source_sha256"], []).append(item["label"])

    def kind(row: dict) -> str:
        return _kind(row, dev_start, dev_end, held)

    segments = {participant["source_sha256"]: _latest(
        [row for row in found if row["source_sha256"] == participant["source_sha256"]], kind) for participant in kept}
    controls = {sha: next((row for row in own if kind(row) == "control"), None) for sha, own in segments.items()}
    researched = {row["trial_id"]: {**row, "status": "passed"} for row in conn.rows_in(
        "SELECT trial_id, trade_start, trade_end FROM trial WHERE trial_id IN ()",
        [participant["trial_id"] for participant in kept], dicts=True)}
    passed = [row for own in segments.values() for row in own if row["status"] == "passed"]
    readings, returns, prints = _readings(conn, [*researched, *(row["trial_id"] for row in passed)])
    prints.update(_fingerprints(conn, [control["trial_id"] for control in controls.values()
                                       if control is not None and control["status"] is not None
                                       and control["trial_id"] not in prints]))
    for participant in kept:
        own, control = segments[participant["source_sha256"]], controls[participant["source_sha256"]]
        cells = [{**_cell(row, kind(row), readings, holdout_until), "superseded": row["superseded"]} for row in own]
        development = _cell(researched[participant["trial_id"]], "development", readings)
        reproduces = _control_reproduces(prints, control, participant["trial_id"])
        rows.append({"source_sha256": participant["source_sha256"], "candidate": participant["candidate"],
                     "run": participant["trial_id"],
                     "development": development, "cells": cells, "control_reproduces": reproduces,
                     "summary": None if reproduces is False else _summary(
                         cells, returns, development, reproduces is True,
                         planned.get(participant["source_sha256"], ()),
                         uncovered.get(participant["source_sha256"], []))})
    rows.sort(key=lambda row: (row["development"]["measures"]["sharpe_365"] is None,
                               -(row["development"]["measures"]["sharpe_365"] or 0), row["run"]))
    prior = None if counted is None else _prior_trials(
        conn, record["line_id"], dev_end, held, {row["trial_id"] for row in found}, counted)
    discount = _discount(rows, returns, None if prior is None else prior["trials"])
    research = conn.one("SELECT COUNT(*) AS n FROM trial WHERE purpose = 'research' AND line_id = %s",
                        (record["line_id"],))
    return {"line": record["name"], "closed": record["closed"], "dev_start": record["dev_start"],
            "dev_end": record["dev_end"], "participants": len(rows),
            "research_trials": research["n"] if research else 0, "discount": discount,
            "holdout_prior_trials": prior,
            "rows": rows, "without_economic_evidence": without}


def decision(source_sha256: str, tested: list[dict]) -> dict:
    """The closing history test's decision on one source from the readings (line_history) of the lines that tested it
    (`tested`): {state, line, candidate, judged_on, falsified_by, missing}. `falsified` names the first line that
    falsified it; else `unfalsified` names the first line that decided it and did not; else `undecided`, its
    `missing` naming per line what the verdict lacks: the summary's `missing`, `control` for a control that does not
    reproduce the research run (no summary), `economic evidence` for a source the test no longer judges; or, when no
    line has a history trial of it, `line history` (it decides only a participant of an open line,
    lines.history_participants)."""
    undecided: list[str] = []
    unfalsified = None
    for found in tested:
        row = next((row for row in found["rows"] if row["source_sha256"] == source_sha256), None)
        summary = row["summary"] if row else None
        if row is None:
            undecided.append(f"{found['line']}: economic evidence")
        elif summary is None:
            undecided.append(f"{found['line']}: control")
        elif summary["state"] == "undecided":
            undecided += [f"{found['line']}: {item}" for item in summary["missing"]]
        elif summary["state"] == "falsified" or unfalsified is None:
            reading = {"state": summary["state"], "line": found["line"], "candidate": row["candidate"],
                       "judged_on": summary["judged_on"], "falsified_by": summary["falsification"]["falsified_by"],
                       "missing": []}
            if reading["state"] == "falsified":
                return reading
            unfalsified = reading
    return unfalsified or {"state": "undecided", "line": None, "candidate": None, "judged_on": None,
                           "falsified_by": [], "missing": undecided or ["line history"]}


def verdict(source_sha256: str, tested: list[dict]) -> dict:
    """decision() as a check: {line, judged_on} of a line that decided the source and did not falsify it, else
    CANDIDATE_FALSIFIED (one falsified it) or HISTORY_UNDECIDED (none decided it; `missing` says what)."""
    found = decision(source_sha256, tested)
    if found["state"] == "falsified":
        raise refuse("CANDIDATE_FALSIFIED", f"the closing history test of {found['line']} falsified "
                                            f"{found['candidate']} ({', '.join(found['falsified_by'])}; judged on the "
                                            f"{found['judged_on']})", missing=(found["line"],))
    if found["state"] == "undecided":
        missing = tuple(found["missing"])
        raise refuse("HISTORY_UNDECIDED", "the closing history test has not decided this candidate: "
                                          + "; ".join(missing), missing=missing)
    return {"line": found["line"], "judged_on": found["judged_on"]}


def tested_lines(conn: db.LedgerConnection, source_sha256: str, market) -> list[dict]:
    """line_history of this source alone on every line with a history trial of it, read on `conn` with the test
    planned on `market`'s days (market_days, read only when such a line exists): what decision reads of each."""
    named = [line_id for (line_id,) in conn.rows(
        "SELECT DISTINCT line_id FROM trial WHERE purpose = 'history' AND source_sha256 = %s ORDER BY line_id",
        (source_sha256,))]
    if not named:
        return []
    checker, records, days = availability.check_identity(), precheck.review_records(conn), market_days(market)
    return [line_history(conn, line_id, None, checker, records, days, source_sha256) for line_id in named]


def require_unfalsified(conn: db.LedgerConnection, source_sha256: str, market) -> dict:
    """verdict() over tested_lines(): a validation registration and Live take only a candidate that its line's
    closing history test decided and did not falsify (20261120-05, user 2026-11-21)."""
    return verdict(source_sha256, tested_lines(conn, source_sha256, market))


def research_history(ledger, market: Callable[[], dict], at: str | None = None, line: str | None = None) -> dict:
    """`research history`: the closing history test of `line`, or of every line with history trials, planned on the
    days of the market `market()` names, resolved only when a line is named or has history trials; `falsification`
    is the rules' fixed design and what they cannot tell."""
    with db.read_as_of(db.profile(ledger), at) as conn:
        commit = db.head_commit(conn)
        counted = status.counted_trials(conn)["counted"]
        checker, records = availability.check_identity(), precheck.review_records(conn)
        named: list[str] = [line] if line is not None else [name for (name,) in conn.rows(
            "SELECT DISTINCT l.name FROM research_line l JOIN trial t ON t.line_id = l.line_id "
            "WHERE t.purpose = 'history' ORDER BY l.name")]
        found = []
        if named:
            days = market_days(market())
            found = [line_history(conn, name, counted, checker, records, days) for name in named]
    return {"ledger_commit": commit, "short_days": SHORT_DAYS,
            "falsification": {"block_days": BLOCK_DAYS, "resamples": RESAMPLES, "seed": SEED, "alpha": ALPHA,
                              "drawdown_quantile": SURPRISE, "limitation": LIMITATION},
            "lines": found}
