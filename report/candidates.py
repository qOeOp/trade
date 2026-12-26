"""The candidate list (`report.candidates`): every candidate's source identity, parent and change, and
each research trial of a registration grid point with its run status and current economic evidence availability, at an
exact ledger version. No score, eligibility mark or ranking; candidates in (strategy_id, revision)
order only for a stable output. A run whose stored records do not verify (LEDGER_CORRUPT,
EXECUTION_IDENTITY) is listed unavailable with that reason; it does not stop the list. The passed research runs with and
without economic evidence (`passed_research_runs`) are the one population the comparison table, `research runs`, the
multiple-testing reading and the state's gap reading read.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime

from ledger import db, sealed_runs
from shared.errors import Refusal
from registration import availability, precheck


UNVERIFIED_RECORDS = ("LEDGER_CORRUPT", "EXECUTION_IDENTITY")  # a run's own records fail to verify


def assess_listed(conn: db.LedgerConnection, trial_id: int, checker: Mapping, records: list,
                  loaded: Mapping | Refusal | None = None) -> dict:
    """availability.assess of one listed run with the call's checker, review records and, when given, its
    sealed_runs.load_runs entry; a run whose stored records do not verify is unavailable (diagnostic only) with the
    refusal as its reason."""
    try:
        if isinstance(loaded, Refusal):
            raise loaded
        return availability.assess(conn, {"trial_id": trial_id}, checker=checker, records=records, loaded=loaded)
    except Refusal as exc:
        if exc.code not in UNVERIFIED_RECORDS:
            raise
        return {"economic_evidence_available": False, "reasons": [f"{exc.code}: {exc.message}"],
                "checker": dict(checker), "limitations": [], "unverified_records": True}


CAPTURES_CHUNK = 20  # runs whose captured bytes a read holds at once (#4821)


def assess_runs(conn: db.LedgerConnection, trial_ids: list[int], checker: Mapping, records: list) -> dict[int, dict]:
    """assess_listed of each run, by trial ID, loaded CAPTURES_CHUNK runs at a time in a listing read without series
    (sealed_runs.load_runs)."""
    assessed = {}
    for at in range(0, len(trial_ids), CAPTURES_CHUNK):
        chunk = trial_ids[at:at + CAPTURES_CHUNK]
        loaded = sealed_runs.load_runs(conn, chunk, series=False, listing=True)
        assessed.update({trial_id: assess_listed(conn, trial_id, checker, records, loaded[trial_id])
                         for trial_id in chunk})
    return assessed


type Assess = Callable[[list[int]], dict[int, dict]]


def assessor(conn: db.LedgerConnection, checker: Mapping, records: list) -> Assess:
    """assess_runs for one reading that asks in several places: each run is loaded and assessed once."""
    assessed: dict[int, dict] = {}

    def assess(trial_ids: list[int]) -> dict[int, dict]:
        assessed.update(assess_runs(conn, [trial_id for trial_id in trial_ids if trial_id not in assessed], checker, records))
        return {trial_id: assessed[trial_id] for trial_id in trial_ids}
    return assess


CANDIDATE_COLUMNS = ("c.strategy_id, c.revision, c.source_sha256, c.entry_class, c.description, "
                     "c.parent_source_sha256, CONCAT(p.strategy_id, '@', p.revision) AS parent, c.difference, c.created_at")
CANDIDATES = "candidate c LEFT JOIN candidate p ON p.source_sha256 = c.parent_source_sha256"


def attempts_of(conn: db.LedgerConnection, checker: dict) -> list[dict]:
    """Every research trial of a registration grid point with its run and the run's availability now."""
    records = precheck.review_records(conn)
    found = []
    rows = conn.dicts("SELECT t.research_registration_id, t.source_sha256, t.trial_id, r.status "
                      "FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id "
                      "WHERE t.research_registration_id IS NOT NULL ORDER BY t.trial_id")
    assessed = assess_runs(conn, [row["trial_id"] for row in rows if row["status"] is not None], checker, records)
    for row in rows:
        value = ({key: assessed[row["trial_id"]][key] for key in ("economic_evidence_available", "reasons")}
                 if row["status"] is not None else {"economic_evidence_available": False, "reasons": ["unfinished"]})
        found.append({"registration_id": row["research_registration_id"], "source_sha256": row["source_sha256"],
                      "trial_id": row["trial_id"],
                      "run_status": row["status"] or "unfinished", "availability": value})
    return found


def candidates(profile, at: str | None = None) -> dict:
    """{ledger_commit, checker, candidates}: the candidate forest at `at` with every attempt."""
    with db.read_as_of(db.profile(profile), at) as conn:
        checker = availability.check_identity()
        rows = conn.dicts(f"SELECT {CANDIDATE_COLUMNS} FROM {CANDIDATES} ORDER BY c.strategy_id, c.revision")
        attempts = attempts_of(conn, checker)
        commit = db.head_commit(conn)
    by_source: dict[str, list[dict]] = {}
    for item in attempts:
        by_source.setdefault(item.pop("source_sha256"), []).append(item)
    listed = []
    for row in rows:
        mine = by_source.get(row["source_sha256"], [])
        listed.append({**row, "attempts": mine,
                       "valid_evidence": any(item["availability"]["economic_evidence_available"] for item in mine)})
    return {"ledger_commit": commit, "checker": checker, "candidates": listed}


def passed_research_runs(conn: db.LedgerConnection, assess: Assess,
                         window: tuple[datetime, datetime] | None = None, universe_rule: object = None,
                         line_ids: Sequence[int] | None = None, from_trial: int = 0) -> tuple[list[dict], list[dict]]:
    """(with, without) economic evidence by `assess` (assessor): every passed research run in trial order, as {candidate, trial_id,
    trade_start, trade_end, universe_rule} (`without` adds the reasons). With `window`, only runs of that trading
    window and `universe_rule`: a line's comparison table. With `line_ids`, only the runs of those lines; with
    `from_trial`, only trials from it on."""
    found, excluded = [], []
    on = "" if line_ids is None else f" AND t.line_id IN ({db.marks(line_ids)})"
    if line_ids is not None and not line_ids:
        return [], []
    rows = [row for row in conn.dicts(
                "SELECT r.trial_id, t.trade_start, t.trade_end, t.universe_rule, c.strategy_id, c.revision FROM run r "
                "JOIN trial t ON t.trial_id = r.trial_id JOIN candidate c ON c.source_sha256 = t.source_sha256 "
                f"WHERE t.purpose = 'research' AND r.status = 'passed'{on} ORDER BY r.trial_id", tuple(line_ids or ()))
            if row["trial_id"] >= from_trial and (window is None or ((row["trade_start"], row["trade_end"]) == window
                                                                     and row["universe_rule"] == universe_rule))]
    assessments = assess([row["trial_id"] for row in rows])
    for row in rows:
        assessed = assessments[row["trial_id"]]
        item = {"candidate": f"{row['strategy_id']}@{row['revision']}", "trial_id": row["trial_id"],
                "trade_start": row["trade_start"], "trade_end": row["trade_end"], "universe_rule": row["universe_rule"]}
        if assessed["economic_evidence_available"]:
            found.append(item)
        else:
            excluded.append({**item, "reasons": assessed["reasons"]})
    return found, excluded
