"""Research facts and the research state (`report.research_status`, `report.research_state`).

Counts are read from the ledger at an exact version, never from what an Agent remembers; the state
puts the current judgments beside read-time facts and the trials no review has covered yet. Nothing
carries a stop flag, score, ranking or eligibility mark but the closing rule's development gate (deflated_range);
nothing is written. A run whose
stored records do not verify counts as diagnostic only, with its reason; it does not stop a count.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, time
import hashlib
import itertools

from ledger import db, lines
from shared.errors import Refusal
from registration import availability, comparability, precheck, register, reproduction
from report import candidates as report_candidates, iteration as report_iteration, measures, seams, splits
from report.testing import carried_looks, counted_trials, deflated_range, judged


SINGLE_KINDS = ("recommendation", "priority")
MANY_KINDS = ("interpretation", "search_exposure")
# The comparison table's measures (the single-run report's), those dominance compares (the plan win rate, the
# fee breakeven multiple and the basket alpha and beta are shown only: win rate is a report dimension, not a target)
# and those where less is better.
TABLE_MEASURES = ("annual_return", "mark_max_drawdown", "sharpe_365", "plan_win_rate", "breakeven_fee_multiple",
                  "alpha_basket", "beta_basket")
DOMINANCE_MEASURES = ("annual_return", "mark_max_drawdown", "sharpe_365")
LOWER_IS_BETTER = ("mark_max_drawdown",)
IDENTITY_COLUMNS = ("trial_id, purpose, source_sha256, execution, comparable_config_sha256, "
                    f"export_sha256, input_start, trade_start, trade_end, {db.IMAGE_DIGEST}")


def _key(row: Mapping) -> str:
    """The hash of a trial's comparable identity (registration.comparable_identity)."""
    identity = {key: None if value is None else str(value)
                for key, value in comparability.comparable_identity(row).items()}
    return hashlib.sha256(db.canonical_json(identity).encode("utf-8")).hexdigest()


def _identities(conn: db.LedgerConnection, wanted: Iterable[int] | None = None,
                matches: Callable[[int, int], bool] | None = None) -> dict[int, dict]:
    """The execution identity of every trial, by trial ID: its execution and image digest,
    and `keys`: the hash of what registration.check_comparable compares (the trial row's comparable
    identity) and those of the trial's exact reproductions, looked for only among `wanted` trials when
    given (a caller that reads no other trial's keys). Runs compare only under one key."""
    rows = conn.dicts(f"SELECT {IDENTITY_COLUMNS} FROM trial ORDER BY trial_id")
    identities = {
        row["trial_id"]: {"execution": row["execution"],
                          "image_digest": row["image_digest"], "keys": [_key(row)]} for row in rows}
    kept = None if wanted is None else set(wanted)
    by_source: dict[str, list[int]] = {}
    for row in rows:
        if row["purpose"] == "research" and (kept is None or row["trial_id"] in kept):
            by_source.setdefault(row["source_sha256"], []).append(row["trial_id"])
    matches = matches or reproduction.matcher(conn)
    for row in rows:
        if row["purpose"] != "explore":
            continue
        for original in by_source.get(row["source_sha256"], ()):
            if matches(row["trial_id"], original):
                identities[original]["keys"].append(identities[row["trial_id"]]["keys"][0])
    return identities


def line_identity(conn: db.LedgerConnection, line: str | int, identities: Mapping[int, dict]) -> dict | None:
    """The execution identity of a research line: that of its latest research trial (ledger.line_trials),
    None before the first. An execution change ends a line (a contract change starts a new ledger); within one, a rebuilt image
    replaces the identity (research-round's changes.md)."""
    own = lines.line_trials(conn, line)["trials"]
    return identities[own[-1]] if own else None


def _same(identity: Mapping | None, other: Mapping | None) -> bool:
    return identity is not None and other is not None and bool(set(identity["keys"]) & set(other["keys"]))


@seams.reading_once
def research_status(ledger, at: str | None = None, line: str | None = None) -> dict:
    """Research fact counts at a ledger version: trials, versions and registration attempts by outcome; only
    counts, versions and the checker identity. `trials` and
    `multiple_testing` leave out reproductions and trials stopped before the strategy ran, listed in
    `excluded_trials`. `carried_looks` names the earlier version lines whose looks the holdout gate counts here.
    `comparison` is the comparison table and `multiple_testing` the
    multiple-testing reading of the line named `line`, a closed one's on the trials at its closing
    (testing.judged; default: the only open line; both null when no line or several lines are open). The research attempts and their outcomes are those of `lines`: the
    line named, else the open lines (L11: a closed line is read when named); a run is assessed for economic
    evidence only when one of them, or the multiple-testing reading, needs it."""
    checker = availability.check_identity()
    with db.read_as_of(db.profile(ledger), at) as conn:
        commit = db.head_commit(conn)
        records = precheck.review_records(conn)
        matches = reproduction.matcher(conn)
        found = counted_trials(conn, matches)
        excluded = {"reproductions": found["reproductions"],
                    "stopped_before_strategy": found["stopped_before_strategy"]}
        carried = carried_looks(conn)
        opened = [item["name"] for item in lines.lines(conn, open_only=True)]
        scope = [lines.read_line(conn, line)["name"]] if line is not None else opened
        attempts = conn.dicts("SELECT t.research_registration_id, t.trial_id, r.status FROM trial t JOIN research_line l "
                              "ON l.line_id = t.line_id LEFT JOIN run r ON r.trial_id = t.trial_id WHERE "
                              f"t.research_registration_id IS NOT NULL AND l.name IN ({db.marks(scope)}) "
                              "ORDER BY t.trial_id", tuple(scope)) if scope else []
        assess = report_candidates.assessor(conn, checker, records)
        counted = {"unfinished": 0, "invalid": 0, "passed": 0, "valid": 0, "diagnostic": 0}
        unverified = []
        passed = assess([row["trial_id"] for row in attempts if row["status"] not in (None, "invalid")])
        for row in attempts:
            if row["status"] is None:
                counted["unfinished"] += 1
            elif row["status"] == "invalid":
                counted["invalid"] += 1
            else:
                counted["passed"] += 1
                reading = passed[row["trial_id"]]
                if reading.get("unverified_records"):
                    unverified.append({"trial_id": row["trial_id"], "reason": reading["reasons"][0]})
                counted["valid" if reading["economic_evidence_available"] else "diagnostic"] += 1
        line = line or (opened[0] if len(opened) == 1 else None)
        testing = judged(conn, line, found["counted"], assess)[1] if line is not None else None
        table = comparison_table(conn, line, assess, matches, testing) if line is not None else None
    return {"ledger_commit": commit, "trials": len(found["counted"]), "multiple_testing": testing,
            "excluded_trials": excluded, "carried_looks": carried, "lines": scope,
            "research_attempts": len(attempts), "audit_passed_research_runs": counted["passed"],
            "valid_research_runs": counted["valid"], "diagnostic_only_research_runs": counted["diagnostic"],
            "invalid_research_runs": counted["invalid"], "unfinished_research_attempts": counted["unfinished"],
            "unverified_runs": unverified, "availability_checker": checker,
            "product_commit": checker["product_commit"], "comparison": table}


# The comparison table

def _dominates(better: Mapping, worse: Mapping) -> bool:
    """Whether `better` is at least as good on every dominance measure and better on one; None never compares."""
    pairs = []
    for name in DOMINANCE_MEASURES:
        mine, theirs = better[name]["value"], worse[name]["value"]
        if mine is None or theirs is None:
            return False
        pairs.append((-mine, -theirs) if name in LOWER_IS_BETTER else (mine, theirs))
    return all(mine >= theirs for mine, theirs in pairs) and any(mine > theirs for mine, theirs in pairs)


# What a table run keeps of each measure: the definitions, populations and lags are `replay report`'s.
TABLE_KEYS = ("value", "sample_size", "null_reason", "standard_error", "pnl_sum")


def _table_measure(measured: Mapping) -> dict:
    return {key: measured[key] for key in TABLE_KEYS if key in measured and (key != "null_reason" or measured[key])}


def comparison_table(conn: db.LedgerConnection, line: str | int, assess: report_candidates.Assess,
                     matches: Callable[[int, int], bool], testing: Mapping | None = None) -> dict:
    """Every passed research run with economic evidence whose trading window is the line's development
    window and whose universe rule is the line's (older candidates and other lines included), with
    its execution identity (_identities), the table measures of its report (TABLE_KEYS of each) and whether another run of
    the same identity dominates it on the dominance measures. `non_dominated` is null for a run missing one.
    `execution_identity` is the line's (line_identity) and `candidates` the candidates with a run of it among the line's own trials (line_trials), and the line's start
    with a run of it; other lines' runs stay in `runs`. Passed runs
    of that window without economic evidence are listed apart with their reasons and no measures. With the
    line's multiple-testing reading (`testing`), each run carries its deflated Sharpe range (deflated_range),
    else null. Each run shows its sub-period and concentration columns (splits.table_columns).
    Nothing is ranked, scored or stored."""
    record = lines.read_line(conn, line)  # LINE_UNKNOWN for a bad name
    identities = _identities(conn, matches=matches)
    current = line_identity(conn, record["line_id"], identities)
    own = set(lines.line_trials(conn, record["line_id"])["trials"])
    passed, without = report_candidates.passed_research_runs(conn, assess, lines.dev_window(record), record["universe_rule"])
    candidates = sorted({row["candidate"] for row in passed if _same(identities[row["trial_id"]], current)
                         and (row["trial_id"] in own or row["candidate"] == record["start"])})
    read = {}
    for trial_id, facts in measures.runs_facts(conn, [row["trial_id"] for row in passed]):
        measured = measures.derive_measures(facts, market=measures.market_for(facts),
                                            wanted=(*TABLE_MEASURES, "net_without_top_instrument"))
        read[trial_id] = (measured, deflated_range(measures.window_returns(facts), testing),
                          splits.table_columns(facts, measured["net_without_top_instrument"]))
    found = [{"candidate": row["candidate"], "trial_id": row["trial_id"],
              "execution_identity": identities[row["trial_id"]],
              "measures": {name: _table_measure(read[row["trial_id"]][0][name]) for name in TABLE_MEASURES},
              "deflated_sharpe": read[row["trial_id"]][1],
              **read[row["trial_id"]][2]}
             for row in passed]
    excluded = [{"candidate": row["candidate"], "trial_id": row["trial_id"],
                 "execution_identity": identities[row["trial_id"]], "reasons": row["reasons"]} for row in without]
    for item in found:
        complete = all(item["measures"][name]["value"] is not None for name in DOMINANCE_MEASURES)
        item["dominated_by"] = [other["trial_id"] for other in found if other is not item
                                and _same(other["execution_identity"], item["execution_identity"])
                                and _dominates(other["measures"], item["measures"])]
        item["non_dominated"] = (not item["dominated_by"]) if complete else None
    return {"line": record["name"], "dev_start": record["dev_start"], "dev_end": record["dev_end"],
            "universe_rule": record["universe_rule"], "execution_identity": current,
            "measures": list(TABLE_MEASURES), "dominance_measures": list(DOMINANCE_MEASURES),
            "lower_is_better": list(LOWER_IS_BETTER), "runs": found,
            "candidates": candidates, "without_economic_evidence": excluded}


# Every run by one measure (`research runs`)

RUN_MEASURES = ("annual_return", "mark_max_drawdown", "sharpe_365", "sharpe_lo", "plan_win_rate", "cycles",
                "daily_turnover", "alpha_basket", "beta_basket")


def _day(moment: datetime) -> str:
    return moment.date().isoformat() if moment.time() == time() else moment.isoformat()


def _identity_groups(found: list[dict], identities: Mapping[int, dict]) -> dict[int, int]:
    """A group number for each run, from 1 in trial order: runs share a group when their identities share a key
    (_same, joined transitively)."""
    parent: dict[int, int] = {}

    def root(trial_id: int) -> int:
        while parent[trial_id] != trial_id:
            trial_id = parent[trial_id]
        return trial_id

    first_with: dict[str, int] = {}
    for row in found:
        parent[row["trial_id"]] = row["trial_id"]
        for key in identities[row["trial_id"]]["keys"]:
            if key in first_with:
                one, other = root(first_with[key]), root(row["trial_id"])
                parent[max(one, other)] = min(one, other)
            else:
                first_with[key] = row["trial_id"]
    numbers: dict[int, int] = {}
    return {row["trial_id"]: numbers.setdefault(root(row["trial_id"]), len(numbers) + 1) for row in found}


@seams.reading_once
def research_runs(ledger, at: str | None = None, line: str | None = None, by: str | None = None,
                  limit: int | None = None) -> dict:
    """Every passed research run with economic evidence of the open lines (L11) or, with `line`, that line's
    comparison table (the same population, passed_research_runs), each with RUN_MEASURES as its single-run report derives
    them, the lines it belongs to (ledger.line_trials) and an execution-identity group. Ordered by trial ID, or by
    the one measure `by` (one of RUN_MEASURES) names: drawdown ascending, the others descending, nulls last,
    ties by trial ID. A listing by one measure, not the comparison table, a recommendation or a score: runs of
    different groups differ in window, instruments, configuration or image, and the first value is the best of
    `runs_listed` runs, which no ledger-wide multiple-testing reading adjusts. `limit` keeps the first runs;
    `groups` and `lines` (the names of the lines the runs kept belong to) cover the runs kept. Nothing is stored."""
    checker = availability.check_identity()
    with db.read_as_of(db.profile(ledger), at) as conn:
        commit = db.head_commit(conn)
        assess = report_candidates.assessor(conn, checker, precheck.review_records(conn))
        if line is not None:
            record = lines.read_line(conn, line)  # LINE_UNKNOWN for a bad name
            found, without = report_candidates.passed_research_runs(conn, assess, lines.dev_window(record), record["universe_rule"])
        else:  # L11: the open lines' runs
            opened = [item["line_id"] for item in lines.lines(conn, open_only=True)]
            found, without = report_candidates.passed_research_runs(conn, assess, line_ids=opened)
        identities = _identities(conn, {row["trial_id"] for row in found})
        groups = _identity_groups(found, identities)
        owners: dict[int, list[str]] = {}  # the line a research run was bound on (ledger.line_trials)
        for trial_id, name in conn.rows("SELECT t.trial_id, l.name FROM trial t JOIN research_line l ON l.line_id = "
                                        "t.line_id WHERE t.purpose = 'research'"):
            owners.setdefault(trial_id, []).append(name)
        listed = []
        derived: dict[int, dict] = {}  # each run's RUN_MEASURES only, so its series go with its chunk
        for trial_id, facts in measures.runs_facts(conn, [row["trial_id"] for row in found]):
            measured = measures.derive_measures(facts, market=measures.market_for(facts), wanted=RUN_MEASURES)
            derived[trial_id] = {key: measured[key] for key in RUN_MEASURES}
        for row in found:
            measured = derived[row["trial_id"]]
            item = {"candidate": row["candidate"], "trial_id": row["trial_id"], "group": groups[row["trial_id"]],
                    "lines": owners.get(row["trial_id"], []),
                    "measures": {key: measured[key]["value"] for key in RUN_MEASURES},
                    "alpha_basket_standard_error": measured["alpha_basket"].get("standard_error")}
            missing = {key: measured[key]["null_reason"] for key in RUN_MEASURES if measured[key]["value"] is None}
            if missing:
                item["null_reasons"] = missing
            listed.append((item, row))
        if by is not None:
            sign = 1 if by == "mark_max_drawdown" else -1
            listed.sort(key=lambda pair: (pair[0]["measures"][by] is None, sign * (pair[0]["measures"][by] or 0),
                                          pair[0]["trial_id"]))
        kept = listed if limit is None else listed[:limit]
        described: dict[int, dict] = {}
        for item, row in kept:
            identity = identities[row["trial_id"]]
            if item["group"] not in described:
                described[item["group"]] = {
                    "group": item["group"],
                    "execution": identity["execution"], "image_digest": identity["image_digest"],
                    "window_start": _day(row["trade_start"]), "window_end": _day(row["trade_end"]),
                    "universe_rule": row["universe_rule"]}
        named = sorted({name for item, _ in kept for name in item["lines"]} | ({line} if line is not None else set()))
    return {"ledger_commit": commit, "line": line, "by": by, "runs_listed": len(listed),
            "without_economic_evidence": len(without), "groups": [described[number] for number in sorted(described)],
            "lines": named, "runs": [item for item, _ in kept]}


# The research state

def _judgment_history(conn: db.LedgerConnection, line_id: int, include: bool, before: int | None) -> dict:
    """Original judgments, including replaced ones; bounded pages without recomputing old facts."""
    (total, replaced), = conn.rows(
        "SELECT COUNT(*), SUM(CASE WHEN n.judgment_id IS NOT NULL THEN 1 ELSE 0 END) "
        "FROM judgment j LEFT JOIN judgment n ON n.supersedes = j.judgment_id WHERE j.line_id = %s", (line_id,))
    result = {"total": int(total), "superseded": int(replaced or 0), "entries": [], "next_before": None}
    if not include:
        return result
    rows = conn.dicts("SELECT j.judgment_id, j.kind, j.based_on_commit, j.body, j.variants, j.decision, j.created_at, j.supersedes, "
                      "n.judgment_id AS superseded_by FROM judgment j LEFT JOIN judgment n "
                      "ON n.supersedes = j.judgment_id WHERE j.line_id = %s "
                      "AND (%s IS NULL OR j.judgment_id < %s) ORDER BY j.judgment_id DESC LIMIT 21",
                      (line_id, before, before))
    page = rows[:20]
    if page:
        ids = [row["judgment_id"] for row in page]
        subjects: dict[int, list[dict]] = {}
        for subject in conn.dicts(f"SELECT {SUBJECT_COLUMNS} FROM {SUBJECTS} WHERE s.judgment_id IN ({db.marks(ids)}) "
                                  "ORDER BY s.judgment_id, s.seq", tuple(ids)):
            subjects.setdefault(subject.pop("judgment_id"), []).append(subject)
        for row in page:
            row["subjects"] = subjects.get(row["judgment_id"], [])
    return {**result, "entries": page, "next_before": page[-1]["judgment_id"] if len(rows) > 20 else None}


# A judgment's subjects with the candidate's name; research_registration_id names a registration.
SUBJECT_COLUMNS = "s.judgment_id, s.seq, s.role, c.strategy_id, c.revision, s.trial_id, s.research_registration_id"
SUBJECTS = "judgment_subject s LEFT JOIN candidate c ON c.source_sha256 = s.source_sha256"


def line_subjects(conn: db.LedgerConnection, line_id: int) -> dict[int, list[dict]]:
    """The subjects of every judgment of a line, superseded ones included, by judgment ID in their order."""
    subjects: dict[int, list[dict]] = {}
    for row in conn.dicts(f"SELECT {SUBJECT_COLUMNS} FROM {SUBJECTS} JOIN judgment j ON j.judgment_id = s.judgment_id "
                          "WHERE j.line_id = %s ORDER BY s.judgment_id, s.seq", (line_id,)):
        subjects.setdefault(row.pop("judgment_id"), []).append(row)
    return subjects


def _judgments(conn: db.LedgerConnection, line_id: int) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {kind: [] for kind in (*SINGLE_KINDS, *MANY_KINDS)}
    rows = conn.dicts("SELECT judgment_id, kind, based_on_commit, body, variants, decision, created_at FROM judgment j WHERE "
                      "line_id = %s AND NOT EXISTS (SELECT 1 FROM judgment n WHERE n.supersedes = j.judgment_id) "
                      "ORDER BY judgment_id", (line_id,))
    subjects = line_subjects(conn, line_id)
    for row in rows:
        found[row["kind"]].append({**row, "subjects": subjects.get(row["judgment_id"], [])})
    for kind in SINGLE_KINDS:
        found[kind] = found[kind][-1:]
    return found


def _subject_facts(conn: db.LedgerConnection, subjects: Sequence[Mapping], checker: Mapping, records: list) -> list[dict]:
    """The read-time facts of each subject, in order. Each candidate and trial is read once however many subjects name
    it, and the runs together: one listing read for their availability, chunked listing reads for the headlines."""
    keys = sorted({(item["strategy_id"], item["revision"]) for item in subjects if item.get("strategy_id") is not None})
    candidates = {key: conn.one("SELECT c.strategy_id, c.revision, c.source_sha256, c.parent_source_sha256, "
                                f"CONCAT(p.strategy_id, '@', p.revision) AS parent, c.difference FROM "
                                f"{report_candidates.CANDIDATES} WHERE c.strategy_id = %s AND c.revision = %s", key)
                  for key in keys}
    named = sorted({item["trial_id"] for item in subjects
                    if item.get("strategy_id") is None and item.get("trial_id") is not None})
    trials = {row["trial_id"]: row for row in conn.rows_in(
        "SELECT t.trial_id, t.purpose, t.source_sha256, r.status FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id "
        "WHERE t.trial_id IN ()", named, dicts=True)}
    ran = [trial_id for trial_id in named if trial_id in trials and trials[trial_id]["status"] is not None]
    assessed = report_candidates.assess_runs(conn, ran, checker, records)
    headlines = {trial_id: {name: derived[name] for name in measures.HEADLINE} for trial_id, derived in (
        (trial_id, measures.derive_measures(facts, wanted=measures.HEADLINE)) for trial_id, facts in measures.runs_facts(
            conn, [trial_id for trial_id in ran if trials[trial_id]["status"] == "passed"
                   and assessed[trial_id]["economic_evidence_available"]]))}

    def facts(subject: Mapping) -> dict:
        if subject.get("strategy_id") is not None:
            return {"candidate": candidates[(subject["strategy_id"], subject["revision"])]}
        if subject.get("trial_id") is not None:
            trial = trials.get(subject["trial_id"])
            if trial is None or trial["status"] is None:
                return {"trial": trial, "availability": None, "headline": None}
            return {"trial": trial, "availability": assessed[trial["trial_id"]],
                    "headline": headlines.get(trial["trial_id"])}
        return {"registration_id": subject.get("research_registration_id")}
    return [facts(subject) for subject in subjects]


def _behind(conn: db.LedgerConnection, trials: list[int], current_image: str | None) -> list[int] | None:
    """The line's passed runs that have not reached the current image (own, or by a reproduction)."""
    if current_image is None:
        return None
    stale: dict[int, str] = {}  # passed run on another image: its source
    stale.update((row["trial_id"], row["source_sha256"]) for row in conn.rows_in(
        f"SELECT r.trial_id, t.source_sha256, {db.TRIAL_IMAGE_DIGEST} FROM run r JOIN trial t ON t.trial_id = r.trial_id "
        "WHERE r.status = 'passed' AND r.trial_id IN ()", trials, dicts=True) if row["image_digest"] != current_image)
    sources = sorted(set(stale.values()))
    explores: list[tuple[int, str]] = []  # (trial, source) of the explores on the current image that can reproduce one
    explores += [(row["trial_id"], row["source_sha256"]) for row in conn.rows_in(
        f"SELECT trial_id, source_sha256, {db.IMAGE_DIGEST} FROM trial WHERE purpose = 'explore' AND source_sha256 IN ()",
        sources, dicts=True) if row["image_digest"] == current_image]
    matches = reproduction.matcher(conn, [*stale, *(later for later, _ in explores)])
    return [trial_id for trial_id in trials if trial_id in stale
            and not any(source == stale[trial_id] and later > trial_id and matches(later, trial_id)
                        for later, source in explores)]


# What an open line without a gate calls for, and what the answer to a recorded recommendation or priority says
# (cli.candidate_commands.judgment_add): a session read either last before it stopped to ask for the closing test (#6196).
GO_ON = ("Go on in this turn with the line's next experiment, unless a gate of `research state` or the user stops it. "
         "Passing the development gate is no stop, nor is the closing test, which you run once the user ends the line.")
# Said before GO_ON when research-round's change of approach is due: told only to go on with the next experiment, a
# session registered seven candidates while the count beside it stood at 5 to 9 (#4286). It refuses nothing.
CHANGE_DUE = ("A change of approach is due: none of the last {runs} research runs raised the recommended development Sharpe "
              "(`review_every` {every}). Before the next registration, as research-round's change of approach says, take the approach the "
              "user has stated since, or else choose another inside this line yourself, and record it with `judgment add --kind priority --decision approach_change`, each of those runs a --subject trial=N.")
MARKET_STEP = ("Wait until market-import holds the line's market day (`market_import_state` reads its progress, `market "
               "coverage` the market's newest day); widen its range with `market follow` only when it leaves that month out.")


def _unresolved_market(record: Mapping) -> list[dict]:
    """A gate when the active market does not hold the line's pinned market day: the line's next
    registration is refused MARKET_DAY_UNRESOLVED and its runs cannot be replayed until the market reaches
    it. Nothing when the market cannot be read."""
    found = seams.current.market_day(record["market_day"])
    if found is None or found["market_day"] is not None:
        return []
    return [{"code": "MARKET_DAY_UNRESOLVED",
             "message": f"the line's market day {record['market_day']} is no day the active market "
                        f"{found['database']} holds, so the line cannot register or replay until the market reaches it",
             "missing": [record["market_day"]]}]


def _facts(profile, commit: str, line: str | None = None) -> dict:
    return {"candidates": report_candidates.candidates(profile, commit)["candidates"],
            "counts": research_status(profile, commit, line=line)}


def _recommended(judged: Mapping) -> str | None:
    """The candidate the line's current recommendation names (`judged`, _judgments), ID@N."""
    recommendation = judged["recommendation"][-1] if judged["recommendation"] else None
    return next((f"{subject['strategy_id']}@{subject['revision']}" for subject in (recommendation or {}).get("subjects", ())
                 if subject["role"] == "recommended" and subject["strategy_id"] is not None), None)


def line_gates(conn: db.LedgerConnection, record: Mapping, gap: Mapping | None = None) -> tuple[list[dict], list[str]]:
    """The gates the next registration on the line `record` (ledger.read_line) would meet, and the steps they call for;
    without a gate, GO_ON, after CHANGE_DUE when the line's `gap` (report.iteration.gap; read here without it) has
    counted REVIEW_EVERY runs."""
    gates: list[dict] = []
    steps: list[str] = []
    try:
        register.require_line_records(conn, record["line_id"])
    except Refusal as exc:
        gates, steps = [{"code": exc.code, "message": exc.message, "missing": list(exc.missing)}], list(exc.next_actions)
    market = _unresolved_market(record)
    gates += market
    steps += [MARKET_STEP] if market else []
    if gates:
        return gates, steps
    gap = gap or report_iteration.gap(conn, record, _recommended(_judgments(conn, record["line_id"])))
    runs = gap["runs_without_narrowing"]
    due = runs is not None and runs >= register.REVIEW_EVERY
    return gates, [*([CHANGE_DUE.format(runs=runs, every=register.REVIEW_EVERY)] if due else []), GO_ON]


@seams.reading_once
def research_state(ledger, line: str | None = None, at: str | None = None, *,
                   history: bool = False, history_before: int | None = None, full: bool = False,
                   current_image: str | None = None) -> dict:
    """The research line's whole record (`line`: ledger.read_line's line_id, name, start, development window,
    market day, universe rule and closing), its execution identity (`execution_identity`, line_identity), the open lines (`open_lines`: name, start, development window and market day of each), its current judgments, the fixed review cadence (`review_every`),
    the trials of the line's execution identity since the last recommendation (`unreviewed_trials`), the trial count of
    the line (every identity: the search on the same data), what its search has repeated or left alone (`iteration`: the
    retunes of each core, runs without raising the recommended development Sharpe and the duties no version changed;
    null without a line) and the gates the next registration would meet
    (with MARKET_DAY_UNRESOLVED when the active market does not hold the line's market day). The
    line is the one named `line`, else the only open line; with no open line `line` is null with
    `line select` as the next step (gate RESEARCH_LINE_REQUIRED), with several the gate is LINE_AMBIGUOUS
    and the next step names one with --line. `next_actions` are the steps the gates call for (each refusal's repair
    from the catalogue); without a gate, GO_ON, after CHANGE_DUE when a change of approach is due.

    By default interpretations and search exposures are those after the current recommendation, with the
    count of earlier ones in `earlier`, and both the read-time facts of their subjects (`facts` in each judgment)
    and `facts` (candidate list, research status) are left out; `full`
    gives every current judgment, the facts and a closed line's summary. A subject carries no null key. `current_image` is the main image's digest reference, as given;
    `runs_behind_image` lists the line's passed runs that have not reached it (null without it)."""
    profile = db.profile(ledger)
    with db.read_as_of(profile, at) as pinned:
        commit = db.head_commit(pinned)
        opened = lines.lines(pinned, open_only=True)
        open_lines = [{key: item[key] for key in ("name", "start", "dev_start", "dev_end", "market_day")}
                      for item in opened]
        line = line or (opened[0]["name"] if len(opened) == 1 else None)
        if line is None:  # no open line, or several: the facts the user chooses from, and the one next step
            if opened:
                needed = [{"code": "LINE_AMBIGUOUS", "message": "several research lines are open; name one with "
                           "--line", "missing": [item["name"] for item in opened]}]
                step = "Name the line to read with `research state --line` (one of open_lines)."
            else:
                needed = [{"code": "RESEARCH_LINE_REQUIRED", "message": "the ledger has no open research line",
                           "missing": ["research-line"]}]
                step = "Select the user's research line with `line select`."
            return {"ledger_commit": commit, "gates": needed, "line": None, "execution_identity": None,
                    "open_lines": open_lines, **{kind: None for kind in SINGLE_KINDS},
                    "review_every": register.REVIEW_EVERY,
                    "interpretations": [], "search_exposures": [], "unreviewed_trials": [], "trials_on_line": 0,
                    "iteration": None,
                    "current_image": current_image, "runs_behind_image": None,
                    "judgment_history": {"total": 0, "superseded": 0, "entries": [], "next_before": None},
                    "earlier": None,
                    "facts": _facts(profile, commit) if full else None,
                    "next_actions": [step]}
        record = lines.read_line(pinned, line)  # LINE_UNKNOWN for a line that does not exist
        if not full:  # a closing summary tells the holdout, which lines opened in the same quarter share
            record["summary"] = None
        line_id = record["line_id"]
        on_line = lines.line_trials(pinned, line_id)
        judged = _judgments(pinned, line_id)
        original = _judgment_history(pinned, line_id, history or history_before is not None, history_before)
        recommendation = judged["recommendation"][-1] if judged["recommendation"] else None
        searched = report_iteration.iteration(pinned, record, _recommended(judged))
        identities = _identities(pinned, on_line["trials"])
        current = line_identity(pinned, line_id, identities)
        unreviewed = [trial_id for trial_id in (
            lines.line_trials(pinned, line_id, since_commit=recommendation["based_on_commit"])["trials"]
            if recommendation else on_line["trials"]) if _same(identities[trial_id], current)]
        earlier = None
        if not full and recommendation is not None:
            earlier = {}
            for kind, name in (("interpretation", "interpretations"), ("search_exposure", "search_exposures")):
                kept = [item for item in judged[kind] if item["judgment_id"] > recommendation["judgment_id"]]
                earlier[name], judged[kind] = len(judged[kind]) - len(kept), kept
        if full:
            checker, records = availability.check_identity(), precheck.review_records(pinned)
            items = list(itertools.chain(*judged.values()))
            found = iter(_subject_facts(pinned, [subject for item in items for subject in item["subjects"]],
                                        checker, records))
            for item in items:
                item["facts"] = [next(found) for _ in item["subjects"]]
        for item in itertools.chain(*judged.values(), original["entries"]):
            item["subjects"] = [{key: value for key, value in subject.items() if value is not None}
                                for subject in item["subjects"]]
        gates, steps = line_gates(pinned, record, searched["gap"])
        behind = _behind(pinned, on_line["trials"], current_image and db.image_digest(current_image))
    # gates first: a consumer that cuts a long answer (the IDE Agent's tools keep the first 20,000 characters) still reads them
    return {"ledger_commit": commit, "gates": gates, "line": record, "execution_identity": current, "open_lines": open_lines,
            **{kind: (judged[kind][-1] if judged[kind] else None) for kind in SINGLE_KINDS},
            "review_every": register.REVIEW_EVERY, "interpretations": judged["interpretation"], "search_exposures": judged["search_exposure"],
            "unreviewed_trials": unreviewed, "trials_on_line": on_line["count"], "iteration": searched, "current_image": current_image, "runs_behind_image": behind,
            "judgment_history": original, "earlier": earlier,
            "facts": _facts(profile, commit, record["name"]) if full else None, "next_actions": steps}
