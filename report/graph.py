"""A research line as a research-graph@4 document, read from the ledger only (`research graph`).

It composes the product's own readers (candidates, the line record, run measures and availability,
registration plans, the comparison, source reviews and judgments) and adds no rule of its own, so
the same ledger commit always gives the same graph. It reads nothing outside the ledger; the
research-graph tool (ide) checks, lays out, renders and compares the document.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
import dataclasses
import multiprocessing

from ledger import db, lines, sealed_runs
from ledger.judgments import DECISION_OPENINGS
from ledger.trials import RUN_PURPOSES
from ledger import targets as line_targets
from shared.errors import Refusal
from shared.refusals import refuse
from registration import availability, precheck, register
from report import candidates as report_candidates
from report import comparison, measures, seams, status

FORMAT = "research-graph@4"
# How a capture ends without a run: the trial stays retryable and carries no evidence (ledger.execution).
ENDED_WITHOUT_RUN = ("interrupted", "host_failure")
MEASURE_KEYS = {"annual_return": "annual_return", "mark_max_drawdown": "max_drawdown", "sharpe_365": "sharpe",
                "plan_win_rate": "plan_win_rate"}
EVENT_KINDS = {"recommendation": "recommendation", "priority": "priority", "interpretation": "interpretation",
               "search_exposure": "other"}
# A priority judgment recording a decision made for the user opens with one of these exactly (`judgment add` refuses
# any other near miss); its event takes the kind beside it, so a reader never parses the judgment's prose.
DECISION_KINDS = dict(zip(DECISION_OPENINGS, ("approach_change", "line_decision"), strict=True))


def _event_kind(kind: str, body: str) -> str:
    """A judgment's event kind: a priority opening with a decision opening is that decision."""
    if kind == "priority":
        found = next((event for opening, event in DECISION_KINDS.items() if body.startswith(opening)), None)
        if found:
            return found
    return EVENT_KINDS.get(kind, "other")


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


class _Lineage:
    """The candidate links of one candidate table (`rows`), built once and walked per line: parents and a shared
    strategy id link candidates; `researched` (research_trials' read) gives each line's research trials and sources."""

    def __init__(self, rows: list[dict], researched: list[dict]):
        self.by_id = {f"{r['strategy_id']}@{r['revision']}": r for r in rows}
        self.linked: dict[str, set[str]] = {key: set() for key in self.by_id}
        self.of_source: dict[str, set[str]] = {}
        by_strategy: dict[str, list[str]] = {}
        for key, row in self.by_id.items():
            self.of_source.setdefault(row["source_sha256"], set()).add(key)
            by_strategy.setdefault(row["strategy_id"], []).append(key)
            if row["parent"] is not None and row["parent"] in self.by_id:
                self.linked[key].add(row["parent"])
                self.linked[row["parent"]].add(key)
        for keys in by_strategy.values():
            for key in keys:
                self.linked[key].update(k for k in keys if k != key)
        self.trials: dict[int, set[int]] = {}
        self.sources: dict[int, set[str]] = {}
        for row in researched:
            self.trials.setdefault(row["line_id"], set()).add(row["trial_id"])
            self.sources.setdefault(row["line_id"], set()).add(row["source_sha256"])
        self.researched = {row["source_sha256"] for row in researched}

    def walk(self, seeds: set[str], elsewhere: set[str]) -> list[dict]:
        """The candidates connected to the seeds, never through a candidate in `elsewhere`, oldest first."""
        seen, todo = set(), [key for key in seeds if key in self.by_id]
        while todo:
            key = todo.pop()
            if key not in seen:
                seen.add(key)
                todo.extend(self.linked[key] - seen - elsewhere)
        return sorted((self.by_id[key] for key in seen), key=lambda r: (r["created_at"], r["strategy_id"], r["revision"]))

    def members(self, line_id: int, start: str) -> tuple[list[dict], set[int]]:
        """The candidates a line's graph draws, oldest first, and its research trials: those connected (walk) to its
        start (`start`) and to the candidates of its research trials, never through a candidate whose research runs
        are all another line's (`elsewhere`): one parent across lines does not draw that line here."""
        sources = self.sources.get(line_id, set())
        seeds = {start}.union(*(self.of_source.get(source, ()) for source in sources))
        elsewhere = set().union(*(self.of_source.get(source, ()) for source in self.researched - sources))
        return self.walk(seeds, elsewhere), self.trials.get(line_id, set())


def research_trials(conn: db.LedgerConnection) -> list[dict]:
    """Every research trial's ID, source and line, in one read (_Lineage's `researched`)."""
    return conn.dicts("SELECT trial_id, source_sha256, line_id FROM trial WHERE purpose = 'research'")


def _candidate_rows(conn: db.LedgerConnection) -> list[dict]:
    return conn.dicts(f"SELECT {report_candidates.CANDIDATE_COLUMNS} FROM {report_candidates.CANDIDATES}")


def _run_reading(conn: db.LedgerConnection, trial_id: int, checker: Mapping, records: list,
                 run: Mapping | Refusal) -> tuple[dict, dict | None]:
    """A sealed run (research or history) as the graph draws it: whether it is eligible (availability), its
    four measures when it is (else why not) and the source check availability read, from its sealed_runs.load_runs entry
    `run`."""
    reading: dict = {"eligible": None, "ineligible_reason": None}
    value = report_candidates.assess_listed(conn, trial_id, checker, records, run)
    reading["eligible"] = bool(value["economic_evidence_available"])
    if reading["eligible"] and not isinstance(run, Refusal):  # a run that refuses is never eligible
        derived = measures.derive_measures(measures.facts_of(run), wanted=MEASURE_KEYS)
        reading.update({field: derived[name]["value"] for name, field in MEASURE_KEYS.items()})
    else:
        reading["ineligible_reason"] = "; ".join(value["reasons"]) or None
    return reading, value.get("source_check")


def _recommendation(conn: db.LedgerConnection, line_id: int, members: list[dict], checker: Mapping,
                    records: list) -> dict | None:
    """What a line's graph summary says of its recommendation, read without drawing the graph: the version its latest
    current recommendation judgment names, since when it has named it (the first of the unbroken latest
    recommendation judgments naming it, superseded ones included, as the graph's events list them), how many of the
    line's research trials came after, and its latest sealed research run on the line read as the graph reads it
    (_run_reading: eligible now, and its measures when it is). None without a recommendation."""
    judged = conn.dicts("SELECT judgment_id, kind, created_at, supersedes FROM judgment WHERE line_id = %s "
                        "ORDER BY judgment_id", (line_id,))
    replaced = {row["supersedes"] for row in judged if row["supersedes"] is not None}
    recommendations = [row for row in judged if row["kind"] == "recommendation"]
    current = [row for row in recommendations if row["judgment_id"] not in replaced]
    if not current:
        return None
    named = {judgment: f"{strategy}@{revision}" for judgment, strategy, revision in conn.rows(
        "SELECT s.judgment_id, c.strategy_id, c.revision FROM judgment_subject s JOIN judgment j ON j.judgment_id = "
        "s.judgment_id JOIN candidate c ON c.source_sha256 = s.source_sha256 WHERE j.line_id = %s AND s.role = "
        "'recommended' ORDER BY s.judgment_id, s.seq", (line_id,))}
    version = named.get(current[-1]["judgment_id"])
    if version is None:
        return None
    since = current[-1]
    for row in reversed(recommendations[:recommendations.index(since) + 1]):
        if named.get(row["judgment_id"]) != version:
            break
        since = row
    mine = conn.dicts("SELECT t.trial_id, t.source_sha256, t.created_at, r.status FROM trial t LEFT JOIN run r ON "
                      "r.trial_id = t.trial_id WHERE t.purpose = 'research' AND t.line_id = %s ORDER BY t.trial_id",
                      (line_id,))
    source = next((r["source_sha256"] for r in members if f"{r['strategy_id']}@{r['revision']}" == version), None)
    last = next((row for row in reversed(mine) if row["source_sha256"] == source and row["status"] is not None), None)
    found = {"recommended": version, "since": _iso(since["created_at"]), "research_runs": len(mine),
             "runs_since": sum(1 for row in mine if row["created_at"] > since["created_at"]),
             "trial_id": None, "eligible": None, "annual_return": None, "max_drawdown": None}
    if last is not None:
        run = sealed_runs.load_runs(conn, [last["trial_id"]], listing=True)[last["trial_id"]]
        reading, _ = _run_reading(conn, last["trial_id"], checker, records, run)
        found.update(trial_id=last["trial_id"], eligible=reading["eligible"],
                     annual_return=reading.get("annual_return"), max_drawdown=reading.get("max_drawdown"))
    return found


def line_list(profile, at: str | None = None, every: bool = False, readings: bool = False,
              full: bool = False) -> dict:
    """`line list`: the open line declarations, or with `every` all of them (ledger.lines.list_lines, whose closing
    summaries `full` adds), each with the
    candidates its graph draws (`candidates`, oldest first), read at the same commit; with `readings` also its
    recommendation as the graph's summary reads it (_recommendation), without drawing the graph."""
    listed = lines.list_lines(db.profile(profile), at, every=every, full=full)
    with db.read_as_of(db.profile(profile), listed["ledger_commit"]) as conn, db.reusing_pinned_reads():
        lineage = _Lineage(_candidate_rows(conn), research_trials(conn))
        checker: dict = availability.check_identity() if readings else {}
        records: list[dict] = precheck.review_records(conn) if readings else []
        for item in listed["lines"]:
            members, _ = lineage.members(item["line_id"], item["start"])
            item["candidates"] = [f"{r['strategy_id']}@{r['revision']}" for r in members]
            if readings:
                item["recommendation"] = _recommendation(conn, item["line_id"], members, checker, records)
    return listed


# The paired test's readings a version's comparison passes on as they are (report.comparison.paired).
COMPARISON_EVIDENCE = ("annual_return_difference", "annual_return_difference_interval", "max_drawdown_difference",
                       "max_drawdown_difference_interval")


def _comparison(profile, registration_id: int, trial_id: int, at: str, checker: Mapping | None = None,
                reviews: list | None = None,
                bootstrap: bool = True) -> tuple[dict | None, list[dict] | None]:
    """(comparison, predictions with outcomes) from the product comparison, or (None, None) when it refuses
    for a comparison fact (no control, not comparable); an environment failure refuses the graph. Without
    `bootstrap` the comparison is None and the predictions are the same.
    `checker` and `reviews` are the graph's own reads at `at`."""
    try:
        found = comparison.compare(profile, registration_id, trial_id, at, bootstrap=bootstrap, checker=checker,
                                   reviews=reviews)
    except Refusal as exc:
        failure = comparison.environment_failure(exc)
        if failure is not None:
            raise failure from exc
        return None, None
    evidence = found.get("evidence") or None
    attribution = found.get("attribution") or {}
    predictions = [{"measure": f"{p.get('slice')}.{p.get('measure')}" if p.get("slice") else p.get("measure"),
                    "direction": p.get("direction"), "reason": p.get("registered_reason"),
                    "outcome": {True: "held", False: "failed"}.get(p.get("same_sign"), "untestable")}
                   for p in attribution.get("predictions") or []] or None
    if evidence is None:
        return None, predictions
    alpha = (((attribution.get("slices") or {}).get("market_exposure") or {}).get("measures") or {}).get("alpha_basket") or {}
    pairwise = alpha.get("pairwise") or {}
    return ({"vs_trial": found.get("control_trial_id"), "mean_daily_log_difference": evidence.get("mean_daily_log_difference"),
             "detectable": evidence.get("detectable_annual_return_difference_80pct_normal_approx"),
             "intervals_cross_zero": comparison.intervals_cross_zero(evidence),
             **{key: evidence.get(key) for key in COMPARISON_EVIDENCE},
             "alpha_basket_difference": pairwise.get("value"), "alpha_basket_difference_se": pairwise.get("standard_error"),
             "summary": None}, predictions)


def _reusing(read: Callable, failures: list[Refusal]) -> Callable:
    """seams.reusing, noting each failure in `failures`: the readers turn them into a missing measure (an
    environment failure refuses the graph, any other is named on it)."""
    def noted(exc: Exception) -> None:
        failures.append((comparison.environment_failure(exc) or exc) if isinstance(exc, Refusal)
                        else refuse("MARKET_RETURNS_UNAVAILABLE", f"{type(exc).__name__}: {exc}"))
    return seams.reusing(read, noted)


def line_counts(profile, line: str, at: str | None = None) -> dict:
    """{trial_counts, ledger_commit}: the counts `research_graph` gives a line (null before its first research trial).
    They cover the whole ledger's trials on the line's contracts, so they move with trials the rest of its graph never
    reads, and this reads them on their own."""
    with db.read_as_of(db.profile(profile), at) as conn:
        return {"trial_counts": status.trial_counts(conn, line, status.counted_trials(conn)["counted"]),
                "ledger_commit": db.head_commit(conn)}


def _refuse_environment(failures: list[Refusal]) -> None:
    for failure in failures:
        if failure.code in comparison.ENVIRONMENT:
            raise failure


def version_comparison(profile, registration_id: int, trial_id: int, at: str) -> dict:
    """{comparison}: a version's comparison as `research_graph` gives it (null when it has none), its
    registration and last research run named; the same refusal for a service the comparison needs."""
    failures: list[Refusal] = []
    with seams.use(market_returns=_reusing(seams.current.market_returns, failures)), db.reusing_pinned_reads():
        found, _ = _comparison(profile, registration_id, trial_id, at)
    _refuse_environment(failures)
    return {"comparison": found}


_WORKER_FAILURES: list[Refusal] = []


def _start_worker(base: seams.Seams) -> None:
    seams.current = dataclasses.replace(base, market_returns=_reusing(base.market_returns, _WORKER_FAILURES))


def _worker_comparison(job: tuple) -> tuple:
    _WORKER_FAILURES.clear()
    return _comparison(*job), list(_WORKER_FAILURES)


def _comparisons(profile, jobs: list[tuple[int, int]], at: str, checker: Mapping, reviews: list, bootstrap: bool,
                 workers: int, base: seams.Seams, failures: list[Refusal]) -> list[tuple[dict | None, list[dict] | None]]:
    """`_comparison` of each (registration_id, trial_id) in job order, in `workers` processes when there are more
    than one: each reads a market window once, its environment failures join `failures`, and the first
    refusal in job order refuses the graph, as in one process."""
    if workers <= 1 or len(jobs) <= 1:
        return [_comparison(profile, registration_id, trial_id, at, checker, reviews, bootstrap)
                for registration_id, trial_id in jobs]
    with ProcessPoolExecutor(min(workers, len(jobs)), mp_context=multiprocessing.get_context("spawn"),
                             initializer=_start_worker, initargs=(base,)) as pool:
        found = []
        for value, noted in pool.map(_worker_comparison, [(profile, registration_id, trial_id, at, checker, reviews,
                                                            bootstrap) for registration_id, trial_id in jobs]):
            found.append(value)
            failures.extend(noted)
        return found


def research_graph(profile, line: str | None = None, at: str | None = None, *, since: str | None = None,
                   workers: int = 1, comparisons: bool = True, counts: bool = True) -> dict:
    """The research-graph@4 document of a line at a ledger version, with the user's targets in force for
    the line at that version (ledger.targets); `since` marks where the scope under study starts. When the
    ledger or market service cannot be read as this code expects it refuses rather than drawing a graph
    whose missing comparisons and measures would look like research facts. With `workers` above one the
    comparisons run in that many processes (the seams in force must pickle); the document is the same.
    Without `comparisons` every version's comparison is null and the rest of the document is the same:
    version_comparison gives one version's. Without `counts` the line's trial counts are null and nothing else changes:
    line_counts gives them, with the refusals their reading has, and a caller that leaves them out must read them. A market read that failed otherwise empties only measures read from it, and
    `scope.market_unread` says so: a graph drawn that way is not reused once the market answers again."""
    failures: list[Refusal] = []
    base = seams.current
    with seams.use(market_returns=_reusing(base.market_returns, failures)), db.reusing_pinned_reads():
        document = _document(profile, line, at, since, comparisons, counts, workers, base, failures)
    _refuse_environment(failures)
    if failures:
        document["scope"]["market_unread"] = f"{failures[0].code}: {failures[0].message}"
    return document


# Tables by how a row added between two commits can reach one line's graph (unchanged_since). A table not named here
# means the graph changed: a new table, or one a change of this module started reading, can only cost a draw.
_UNREAD = frozenset({"ledger_head"})
# A registration's grid points and comparison design are read only through a trial that names it, and the trial is
# added after them: added rows of these reach nothing by themselves. A registration itself is also read by its line's
# gates (register.require_line_records reads retry_of), so _changed looks at it.
_BY_REGISTRATION = ("registration_grid_point", "comparison_design")
_BY_TRIAL = ("run", "run_cycle", "run_return", "run_reading", "trial_capture", "trial_file", "trial_instrument")


def unchanged_since(profile, line: str, since: str, at: str | None = None) -> dict:
    """{unchanged, reason, since, ledger_commit}: whether `research_graph` of a named line gives the same document at
    `at` as at `since`, its scope's commit and its trial counts aside (line_counts reads those), and every comparison the same, from what changed between the two
    commits. True only when every change is a row added that cannot reach the line (_changed says which can); anything
    it does not recognize answers False, so a wrong False costs a draw and the reasons say why. Writes nothing."""
    with db.read_as_of(db.profile(profile), at) as conn:
        commit = db.head_commit(conn)
        resolved = db.resolve_commit(conn, since)
        reason = None if resolved == commit else _changed(conn, line, resolved, commit)
    return {"unchanged": reason is None, "reason": reason, "since": resolved, "ledger_commit": commit}


def _changed(conn, line: str, since: str, commit: str) -> str | None:
    """What keeps a line's graph from being the same at `commit` as at `since`, or None. Rows are only ever added to
    what a graph reads, so one deleted or modified answers at once (a run's reading replaced by a reseal among them);
    otherwise the question is what an added row reaches:
    - a candidate connected to the line's versions, or sharing a source with them;
    - a trial of a source of those versions or of the controls their registrations name;
    - a research trial of the line itself;
    - what hangs off such a trial: its run, stored records, capture and evidence bundles;
    - a source review of one of those sources, or a failed review whose source has the code of one of them
      (precheck.code_digests);
    - a registration of this line naming another in retry_of (it can lift the line's INTERPRETATION_REQUIRED gate);
    - a judgment of this line, a line declaration or closing, the targets, the schema, or any file added to an
      existing bundle.
    A review of another source, another line's judgment or any other registration is read by nothing here."""
    pair = (since, commit)
    # dolt_diff_summary's schema_change also marks a table whose AUTO_INCREMENT moved, so it cannot tell.
    for row in conn.dicts("SELECT from_table_name, to_table_name FROM dolt_schema_diff(%s, %s)", pair):
        return f"the table {row['to_table_name'] or row['from_table_name']} itself changed"
    tables = {row["to_table_name"] for row in conn.dicts("SELECT to_table_name FROM dolt_diff_summary(%s, %s) "
                                                         "WHERE data_change", pair)}
    tables -= _UNREAD
    known = {"candidate", "trial", "evidence", "evidence_bundle", "evidence_content", "judgment", "judgment_subject",
             "research_registration", "source_review", *_BY_TRIAL, *_BY_REGISTRATION}
    if tables - known:
        return f"{sorted(tables - known)[0]} changed"
    for row in conn.dicts("SELECT table_name, rows_deleted, rows_modified FROM dolt_diff_stat(%s, %s)", pair):
        if row["table_name"] in tables and (row["rows_deleted"] or row["rows_modified"]):
            return f"a row of {row['table_name']} was deleted or modified"
    if not tables:
        return None

    def added(table: str, *columns: str) -> list[tuple]:
        names = ", ".join(f"to_{column}" for column in columns)
        return conn.rows(f"SELECT DISTINCT {names} FROM dolt_diff(%s, %s, '{table}') WHERE diff_type = 'added'", pair)

    record = lines.read_line(conn, line)
    lineage = _Lineage(_candidate_rows(conn), research_trials(conn))
    members, _ = lineage.members(record["line_id"], record["start"])
    connected = lineage.walk({f"{r['strategy_id']}@{r['revision']}" for r in members}, set())
    sources = {r["source_sha256"] for r in connected}
    trials = dict(conn.rows("SELECT trial_id, source_sha256 FROM trial"))
    for (control,) in conn.rows("SELECT DISTINCT r.control_trial_id FROM trial t JOIN research_registration r ON "
                                "r.registration_id = t.research_registration_id WHERE r.control_trial_id IS NOT NULL "
                                f"AND t.source_sha256 IN ({', '.join(['%s'] * len(sources)) or 'NULL'})",
                                tuple(sorted(sources))):
        if control in trials:
            sources.add(trials[control])
    own = set(lines.line_trials(conn, line)["trials"])

    def reaches(trial_id: int | None) -> bool:
        return trial_id is not None and (trial_id not in trials or trials[trial_id] in sources or trial_id in own)

    if "candidate" in tables:
        ids = {(r["strategy_id"], r["revision"]) for r in connected}
        for strategy, revision, source in added("candidate", "strategy_id", "revision", "source_sha256"):
            if (strategy, revision) in ids or source in sources:
                return f"version {strategy}@{revision} joins the line"
    for table in ("trial", *_BY_TRIAL):
        if table in tables:
            for (trial_id,) in added(table, "trial_id"):
                if reaches(trial_id):
                    return f"{table} of trial {trial_id} reaches the line"
    if "research_registration" in tables:
        for registration_id, line_id, retry_of in added("research_registration", "registration_id", "line_id",
                                                        "retry_of"):
            if line_id == record["line_id"] and retry_of is not None:
                return f"registration {registration_id} of the line retries registration {retry_of}"
    new_sources: set[str] = set()  # reviewed sources whose failed review may make them a twin of the line's code
    if "source_review" in tables:
        for review_id, reviewed in added("source_review", "review_id", "source_sha256"):
            if reviewed in sources:
                return f"source review {review_id} is of a source of the line"
            new_sources.add(reviewed)
    twins = new_sources & precheck.failed_sources(conn) if new_sources else set()
    if twins:  # availability.source_reviews: a failed review of a source with the same code masks the line's runs
        codes = precheck.code_digests(conn, twins | sources)
        line_codes = {codes[sha] for sha in sources if sha in codes}
        for sha in sorted(twins):
            if codes.get(sha) in line_codes:
                return f"source {sha} with a failed review has the code of a source of the line"
    bundles = dict(added("evidence_bundle", "bundle", "trial_id")) if "evidence_bundle" in tables else {}
    filed = {bundle for (bundle,) in added("evidence", "bundle")} if "evidence" in tables else set()
    if filed - set(bundles):
        return f"a file was added to the existing bundle {sorted(filed - set(bundles))[0]}"
    for bundle, trial_id in sorted(bundles.items()):
        if reaches(trial_id):
            return f"{bundle} reaches the line"
    if "judgment" in tables or "judgment_subject" in tables:
        ids = {judgment for (judgment,) in added("judgment", "judgment_id")} if "judgment" in tables else set()
        ids |= {judgment for (judgment,) in added("judgment_subject", "judgment_id")} if "judgment_subject" in tables else set()
        if ids and conn.rows(f"SELECT 1 FROM judgment WHERE line_id = %s AND judgment_id IN "
                             f"({', '.join(['%s'] * len(ids))}) LIMIT 1", (record["line_id"], *sorted(ids))):
            return "a judgment of the line was added"
    return None


def _document(profile, line_name: str | None, at: str | None, since: str | None, bootstrap: bool, counts: bool, workers: int,
              base: seams.Seams, failures: list[Refusal]) -> dict:
    profile = db.profile(profile)
    checker = availability.check_identity()
    with db.read_as_of(profile, at) as conn:
        commit = db.head_commit(conn)
        line = line_name or lines.open_line(conn)["name"]
        record = lines.read_line(conn, line)
        in_force = line_targets.targets_for(conn, record["line_id"])
        members, on_line = _Lineage(_candidate_rows(conn), research_trials(conn)).members(record["line_id"],
                                                                                          record["start"])
        source_of = {f"{r['strategy_id']}@{r['revision']}": r["source_sha256"] for r in members}
        wanted = sorted(set(source_of.values()))
        text_of = {r["source_sha256"]: bytes(r["source"]).decode() for r in conn.dicts(
            f"SELECT source_sha256, source FROM candidate WHERE source_sha256 IN ({', '.join(['%s'] * len(wanted))})",
            tuple(wanted))} if wanted else {}
        trial_counts = status.trial_counts(conn, line, status.counted_trials(conn)["counted"]) if counts else None
        # the gates the next registration would meet (register.require_line_records: LINE_ENDED first) only;
        # `research state` also gives MARKET_DAY_UNRESOLVED
        try:
            register.require_line_records(conn, record["line_id"])
            gates: list[dict] = []
        except Refusal as exc:
            gates = [{"code": exc.code, "message": exc.message}]
        records = precheck.review_records(conn)
        attempts = dict(conn.rows("SELECT trial_id, research_registration_id FROM trial WHERE research_registration_id "
                                  "IS NOT NULL"))
        judged = conn.dicts("SELECT judgment_id, kind, body, created_at, supersedes FROM judgment WHERE line_id = %s "
                            "ORDER BY judgment_id", (record["line_id"],))
        subjects = status.line_subjects(conn, record["line_id"])
        replaced = {row["supersedes"] for row in judged if row["supersedes"] is not None}
        since_at = None
        if since is not None:
            since_at = conn.one("SELECT date FROM dolt_log WHERE commit_hash = %s", (db.resolve_commit(conn, since),))
        trials_of: dict[str, list[dict]] = {key: [] for key in source_of}
        source_checks: dict[int, dict] = {}  # a research run's availability source_check, by trial
        owner = {sha: key for key, sha in source_of.items()}
        drawn = []
        for row in conn.dicts("SELECT t.trial_id, t.purpose, t.line_id, t.source_sha256, t.created_at, r.status, c.outcome_kind, "
                              "c.outcome_detail FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id "
                              "LEFT JOIN trial_capture c ON c.trial_id = t.trial_id ORDER BY t.trial_id"):
            key = owner.get(row["source_sha256"])
            if key is None or (row["purpose"] == "research" and row["trial_id"] not in on_line) or (
                    row["purpose"] == "history" and row["line_id"] != record["line_id"]):
                continue  # another line's run, or its closing history test, which tells the holdout this line may share
            drawn.append((key, row))
        read = [row["trial_id"] for _, row in drawn if row["purpose"] in RUN_PURPOSES and row["status"] is not None]
        readings = {}  # availability and the measures, one batch's series held at a time
        for batch in measures.series_batches(conn, read):
            for trial_id, run in sealed_runs.load_runs(conn, batch, listing=True).items():
                readings[trial_id] = _run_reading(conn, trial_id, checker, records, run)
        for key, row in drawn:
            trial = {"trial_id": row["trial_id"], "purpose": row["purpose"], "status": row["status"],
                     "annual_return": None, "max_drawdown": None, "sharpe": None, "plan_win_rate": None,
                     "eligible": None, "ineligible_reason": None, "at": _iso(row["created_at"])}
            if row["status"] is None and row["outcome_kind"] in ENDED_WITHOUT_RUN:  # sealed, retryable, no evidence
                trial["ended"] = {"kind": row["outcome_kind"], "detail": row["outcome_detail"]}
            if row["trial_id"] in readings:
                reading, check = readings[row["trial_id"]]
                trial.update(reading)
                if check is not None:
                    source_checks[row["trial_id"]] = check
            trials_of[key].append(trial)
        plans: dict[str, tuple[int, dict]] = {}
        registered: dict[int, dict] = {}  # each registration read once, however many grid points it has
        for key, trials in trials_of.items():  # the registration the latest run was bound through, else the latest trial
            ran = [t for t in trials if t["status"] is not None]
            registration = next((attempts[t["trial_id"]] for t in (*reversed(ran), *reversed(trials))
                                 if t["trial_id"] in attempts), None)
            if registration is not None:
                if registration not in registered:
                    registered[registration] = register.load_registration(conn, registration)
                plans[key] = (registration, registered[registration])

    current = [row for row in judged if row["judgment_id"] not in replaced]
    recommendations = [row for row in current if row["kind"] == "recommendation"]
    latest = subjects.get(recommendations[-1]["judgment_id"], []) if recommendations else []
    chosen = {f"{s['strategy_id']}@{s['revision']}" for s in latest
              if s["role"] == "recommended" and s["strategy_id"] is not None}
    candidates: list[dict] = []
    events: list[dict] = []
    bodies: list[Mapping] = []
    jobs: list[tuple[int, int, int]] = []
    for row in members:
        key = f"{row['strategy_id']}@{row['revision']}"
        trials = trials_of[key]
        research = [t for t in trials if t["purpose"] == "research"]
        ran = [t for t in research if t["status"] is not None]  # an open or killed trial says nothing yet
        registration, plan = plans.get(key, (None, {}))
        body = plan.get("body") or {}
        reviews = []
        for rec in records:
            if rec["source_sha256"] != source_of[key]:
                continue
            checks = [{"name": name, "status": rec[name].get("status"), "note": rec[name].get("note")}
                      for name in precheck.ITEMS if isinstance(rec.get(name), Mapping)]
            reviews.append({"review_id": rec["review_id"], "verdict": rec["verdict"], "at": _iso(rec["created_at"]),
                            "checks": checks})
            if rec["verdict"] == "failed":
                # The consequence is availability's, not re-derived here: the runs it counts this review against,
                # and the runs it names the review ignored for (a resolved zero-activity failure) with its reason.
                checked = [(t["trial_id"], source_checks[t["trial_id"]]) for t in research if t["trial_id"] in source_checks]
                masked = [trial_id for trial_id, check in checked
                          if any(r["review_id"] == rec["review_id"] and r["verdict"] == "failed" for r in check["reviews"])]
                kept: dict[str, list[int]] = {}
                for trial_id, check in checked:
                    for skipped in check["ignored"]:
                        if skipped["review_id"] == rec["review_id"]:
                            kept.setdefault(skipped["reason"], []).append(trial_id)
                text = (f"failed source review of {key} ({', '.join(c['name'] for c in checks if c['status'] == 'failed') or 'unspecified'}); "
                        f"runs of this source without economic evidence by it: {masked or 'none'}")
                text += "".join(f"; not counted for {ids}: {reason}" for reason, ids in kept.items())
                events.append({"at": _iso(rec["created_at"]), "kind": "eligibility_change",
                               "ref": f"source review {rec['review_id']}", "text": text, "recommends": None})
        if ran and ran[-1]["status"] == "passed" and ran[-1]["trial_id"] in attempts:
            jobs.append((len(candidates), attempts[ran[-1]["trial_id"]], ran[-1]["trial_id"]))
        trial_ids = {t["trial_id"] for t in trials}
        interpretation = next((row["body"] for row in reversed(current) if row["kind"] == "interpretation" and any(
            s["trial_id"] in trial_ids or (registration is not None and s["research_registration_id"] == registration)
            for s in subjects.get(row["judgment_id"], []))), None)
        if ran and ran[-1]["eligible"] is False:  # a recommendation does not outlive lost evidence
            state = "masked"
        elif key in chosen:
            state = "recommended"
        elif not ran and any(r["verdict"] == "failed" for r in reviews):  # no retry registers on a failed review
            state = "precheck_failed"
        elif not ran and research and "ended" in research[-1]:  # its latest research replay ended without a run
            state = "interrupted"
        elif not ran:
            state = "unrun"
        else:
            state = "superseded"
        found_rationale = body.get("rationale")
        rationale: Mapping = found_rationale if isinstance(found_rationale, Mapping) else {}
        candidates.append({
            "id": key, "parent": row["parent"],
            "created_at": _iso(row["created_at"]), "change": row["difference"] or row["description"],
            "source": text_of[source_of[key]],
            "duties": body.get("changed_duties"), "hypothesis": rationale.get("conjecture"),
            "predictions": None, "registration": None if registration is None else str(registration),
            "control_trial": plan.get("control_trial_id"),
            "trials": trials, "comparison": None, "reviews": reviews, "interpretation": interpretation,
            "status": state})
        bodies.append(body)
    found = _comparisons(profile, [(registration, trial_id) for _, registration, trial_id in jobs], commit, checker,
                         records, bootstrap,
                         workers, base, failures)
    for (index, _, _), (comparison_value, predictions) in zip(jobs, found, strict=True):
        candidates[index].update(comparison=comparison_value, predictions=predictions)
    for candidate, body in zip(candidates, bodies, strict=True):
        if candidate["predictions"] is None and isinstance(body.get("prediction"), Mapping):
            candidate["predictions"] = [
                {"measure": f"{p.get('slice')}.{p.get('measure')}" if p.get("slice") else p.get("measure"),
                 "direction": p.get("direction"), "outcome": None}
                for p in body["prediction"].get("mechanism") or []] or None
    keys = {c["id"] for c in candidates}
    for row in judged:
        recommended = next((f"{s['strategy_id']}@{s['revision']}" for s in subjects.get(row["judgment_id"], [])
                            if s["role"] == "recommended" and s["strategy_id"] is not None), None)
        events.append({"at": _iso(row["created_at"]), "kind": _event_kind(row["kind"], row["body"]),
                       "ref": f"judgment {row['judgment_id']}", "text": row["body"].split("\n", 1)[0][:300],
                       "recommends": recommended if recommended in keys else None})
    events.append({"at": _iso(record["created_at"]), "kind": "line_change", "ref": line,
                   "text": f"line selected; start {record['start']}", "recommends": None})
    events.sort(key=lambda e: e["at"] or "")
    targets = None if in_force is None else {key: in_force[key] for key in ("max_drawdown", "annual_return")}
    return {
        "format": FORMAT, "source": "ledger",
        "scope": {"ledger_commit": commit, "start": _iso(since_at["date"]) if since_at else None, "end": None},
        "line": {"name": line, "start": record["start"], "window": [record["dev_start"], record["dev_end"]],
                 "market_day": record["market_day"], "targets": targets, "trial_counts": trial_counts,
                 "gates": gates},
        "candidates": candidates, "events": events,
        "gaps": [
            "Runs without economic evidence carry no measures (the product masks them); their reasons are kept.",
            "Status: masked is a version whose latest research run has no economic evidence, even when the latest "
            "recommendation names it (the recommendation stays an event); recommended is that recommendation's "
            "recommended subject otherwise; superseded is any other version with economic evidence; interrupted is a "
            "version without a run whose latest research replay was sealed interrupted or as a host failure (its "
            "trial's `ended`); precheck_failed and unrun come from reviews.",
            "Research runs are the line's own (its window and market day); other trials of a version are kept "
            "by source. A version whose research runs are all another line's is left out, with what only it links.",
            "Research and history runs carry their eligibility and measures; other trials carry neither.",
            "Interpretation is the latest current interpretation judgment naming the version's registration or trials.",
            "Times are the ledger's UTC times without a zone.",
        ] + ([] if targets else ["No targets are set for this line or as the ledger default at this version."]),
    }
