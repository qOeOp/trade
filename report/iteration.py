"""The line's iteration (`report.iteration`, `research state`'s `iteration`): what research-round counts before a
registration or a change of approach (its retune cap, its change of approach and the duties it lists then), read from
the candidates' sources, the registration bodies, the runs and the judgments at the commit read. Nothing is stored,
scored or refused.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping

from ledger import db, lines, strategies
from registration import availability, precheck, register
from report import candidates as report_candidates, measures


_NUMBER = "<number>"  # what every number literal, and arithmetic over number literals only, reads as
_SPELLED = re.compile(r"[+-]?(\d[\d_]*(\.[\d_]*)?|\.\d[\d_]*)([eE][+-]?\d+)?")  # a finite number written as a string


class _Numbers(ast.NodeTransformer):
    @staticmethod
    def _number(node: ast.AST) -> ast.Name:
        return ast.copy_location(ast.Name(id=_NUMBER, ctx=ast.Load()), node)

    @staticmethod
    def _is(node: ast.AST) -> bool:
        return isinstance(node, ast.Name) and node.id == _NUMBER

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        numeric = isinstance(node.value, (int, float, complex)) and not isinstance(node.value, bool)
        return self._number(node) if numeric else node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        node.args = [self._number(arg) if self._spelled(arg) else arg for arg in node.args]
        for keyword in node.keywords:
            if self._spelled(keyword.value):
                keyword.value = self._number(keyword.value)
        return node

    @staticmethod
    def _spelled(node: ast.AST) -> bool:
        """A number spelled as a call's string argument (`Decimal("0.07")`, `Price.from_str("100.5")`)."""
        return isinstance(node, ast.Constant) and isinstance(node.value, str) \
            and _SPELLED.fullmatch(node.value.strip()) is not None

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self.generic_visit(node)
        return self._number(node) if self._is(node.operand) else node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        return self._number(node) if self._is(node.left) and self._is(node.right) else node


def rules_of(source: bytes) -> str:
    """A strategy source's rules: its syntax tree without docstrings (the duty header included) and with every
    number literal, every number spelled as a call's string argument (`Decimal("0.07")`), and arithmetic over number
    literals only, read as one placeholder. Two sources of equal rules differ only in such numbers: a change between
    them is a retune (research-round). A rule written as another string, a flag or a new name is a rule here; a sizing
    change written as code reads as one, and `iteration` reads it as a retune when its runs trade its parent's path."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(_Numbers().visit(tree))


def development_sharpe(facts: Mapping) -> float | None:
    """A run's development Sharpe (measures' sharpe_365, raw: not deflated, so it does not fall as trials grow), the
    reading research-round's change of approach counts progress on (sharpe-closing-rule-20261220.zh.md 2)."""
    return measures.derive_measures(facts, wanted=("sharpe_365",))["sharpe_365"]["value"]


def _approach_changed_through(conn: db.LedgerConnection, line_id: int) -> int | None:
    """The newest trial an `approach_change` judgment of the line names, superseded ones included."""
    (through,), = conn.rows("SELECT MAX(s.trial_id) FROM judgment j JOIN judgment_subject s ON s.judgment_id = "
                            "j.judgment_id WHERE j.line_id = %s AND j.decision = 'approach_change'", (line_id,))
    return through


def gap(conn: db.LedgerConnection, record: Mapping, recommended: str | None) -> dict:
    """The recommended candidate's development Sharpe and how many of the line's sealed research runs since one
    raised it.

    The reference is the development Sharpe of the recommended candidate's latest passed research run with economic
    evidence on the line's development window; each later such run with a higher one becomes the reference. Counted
    are the line's sealed research runs (any status: one without economic evidence never raises it) after the
    reference run and after the newest trial an `approach_change` judgment names."""
    found: dict = {"reference_trial": None, "development_sharpe": None, "runs_without_narrowing": None,
                   "null_reason": None}
    if recommended is None:
        found["null_reason"] = "no recommendation"
        return found
    strategy_id, _, revision = recommended.rpartition("@")
    own = [trial_id for (trial_id,) in conn.rows(
        "SELECT r.trial_id FROM run r JOIN trial t ON t.trial_id = r.trial_id JOIN candidate c ON c.source_sha256 = "
        "t.source_sha256 WHERE t.purpose = 'research' AND r.status = 'passed' AND t.line_id = %s AND c.strategy_id = %s "
        "AND c.revision = %s ORDER BY r.trial_id", (record["line_id"], strategy_id, int(revision)))]
    passed, _ = (report_candidates.passed_research_runs(conn, report_candidates.assessor(conn, availability.check_identity(), precheck.review_records(conn)),
                                      lines.dev_window(record), record["universe_rule"], [record["line_id"]], own[0])
                 if own else ([], []))
    start = next((row for row in reversed(passed) if row["candidate"] == recommended), None)
    if start is None:
        found["null_reason"] = "the recommended candidate has no passed research run with economic evidence on the " \
                               "line's development window"
        return found
    reference_trial, reference = start["trial_id"], None
    for trial_id, facts in measures.runs_facts(conn, [row["trial_id"] for row in passed
                                                      if row["trial_id"] >= start["trial_id"]]):
        sharpe = development_sharpe(facts)
        if trial_id == start["trial_id"]:
            reference = sharpe
        elif reference is not None and sharpe is not None and sharpe > reference:
            reference_trial, reference = trial_id, sharpe
    if reference is None:
        found.update(reference_trial=reference_trial, null_reason="the recommended run's development Sharpe is missing")
        return found
    since = max(reference_trial, _approach_changed_through(conn, record["line_id"]) or 0)
    (runs,), = conn.rows("SELECT COUNT(*) FROM run r JOIN trial t ON t.trial_id = r.trial_id WHERE t.purpose = "
                         "'research' AND t.line_id = %s AND r.trial_id > %s", (record["line_id"], since))
    found.update(reference_trial=reference_trial, development_sharpe=reference, runs_without_narrowing=int(runs))
    return found


def iteration(conn: db.LedgerConnection, record: Mapping, recommended: str | None) -> dict:
    """What the line's search has repeated or left alone, at the commit `conn` reads (research-round's counts):

    - `retunes`: per core with a retune on the line, as {core, count, registrations}: the line's registrations
      (retries left out) whose every grid candidate is a retune of its parent with that core (the nearest ancestor
      whose change is no retune; a root is a core). A retune changes only numbers (rules_of equal) or trades its
      parent's path (same_path: a sizing change written as code, or a rule that never fires). A run without cycles
      trades no path: nothing sized there tells a sizing change from a rule.
    - `gap` (gap): the recommended candidate's development Sharpe and `runs_without_narrowing`, after
      `approach_changed_through` (the newest trial an `approach_change` judgment names, superseded ones
      included).
    - `untouched_duties`: the duties no registration of the line names in changed_duties; `recommended_default_duties`:
      those the recommended candidate's header states `default`.
    - `recent_changed_duties`: the changed_duties of the line's last REVIEW_EVERY registrations (retries left out).
    - `adopted_duties`: over the line's derived registrations (retries left out), how many duties the first grid
      candidate's header turns `adopted` from its parent's (`added`) and turns from `adopted` (`removed`).

    Candidate, registration and subject rows are read once; sources only of the grid candidates and their ancestors up
    to their cores, the recommended candidate and each registration's first grid candidate's parent, each parsed
    once; cycles only of runs whose summaries match, of a candidate whose rules differ from its parent's."""
    line_id = record["line_id"]
    names, parent_of = {}, {}
    for row in conn.dicts("SELECT strategy_id, revision, source_sha256, parent_source_sha256 FROM candidate"):
        names[row["source_sha256"]] = f"{row['strategy_id']}@{row['revision']}"
        parent_of[row["source_sha256"]] = row["parent_source_sha256"]
    sha_of = {name: sha for sha, name in names.items()}
    registrations = {row["registration_id"]: {"duties": sorted(db.json_column(row["duties"]) or []), "grid": []}
                     for row in conn.dicts("SELECT registration_id, JSON_EXTRACT(body, '$.changed_duties') AS duties "
                                           "FROM research_registration WHERE line_id = %s AND retry_of IS NULL "
                                           "ORDER BY registration_id", (line_id,))}
    for row in conn.dicts("SELECT g.registration_id, g.source_sha256 FROM registration_grid_point g JOIN "
                          "research_registration r ON r.registration_id = g.registration_id JOIN candidate c ON "
                          "c.source_sha256 = g.source_sha256 WHERE r.line_id = %s AND r.retry_of IS NULL "
                          "ORDER BY g.registration_id, c.strategy_id, c.revision", (line_id,)):
        registrations[row["registration_id"]]["grid"].append(row["source_sha256"])
    texts: dict[str, bytes] = {}

    def load(shas: Iterable[str | None]) -> None:
        wanted = sorted({sha for sha in shas if sha is not None} - texts.keys())
        texts.update((row["source_sha256"], bytes(row["source"])) for row in conn.rows_in(
            "SELECT source_sha256, source FROM candidate WHERE source_sha256 IN ()", wanted, dicts=True))

    parsed: dict[str, str] = {}

    def rules(sha: str) -> str:
        if sha not in parsed:
            parsed[sha] = rules_of(texts[sha])
        return parsed[sha]

    runs_of: dict[str, list[dict]] = {}
    cycles_of: dict[int, list[tuple]] = {}

    def load_runs(shas: Iterable[str | None]) -> None:
        """Each passed research run of `shas`: its inputs, window and configuration (`key`), and its cycles' count,
        first and last opening and their sum in seconds (`summary`), so only runs that may match read their cycles."""
        wanted = sorted({sha for sha in shas if sha is not None} - runs_of.keys())
        runs_of.update((sha, []) for sha in wanted)
        found = conn.rows_in("SELECT t.trial_id, t.source_sha256, t.export_sha256, t.comparable_config_sha256, "
                             "t.execution, t.trade_start, t.trade_end FROM trial t JOIN run r ON r.trial_id = "
                             "t.trial_id WHERE t.purpose = 'research' AND r.status = 'passed' AND t.source_sha256 "
                             "IN ()", wanted, dicts=True)
        summaries = {row[0]: tuple(row[1:]) for row in conn.rows_in(
            "SELECT trial_id, COUNT(*), MIN(ts_opened_ns), MAX(ts_opened_ns), SUM(ts_opened_ns DIV 1000000000) FROM "
            "run_cycle WHERE trial_id IN () GROUP BY trial_id", [row["trial_id"] for row in found])}
        for row in found:
            runs_of[row["source_sha256"]].append({
                "trial_id": row["trial_id"], "summary": summaries.get(row["trial_id"]),
                "key": (row["export_sha256"], row["comparable_config_sha256"], row["execution"], row["trade_start"],
                        row["trade_end"])})

    def cycles(trial_id: int) -> list[tuple]:
        if trial_id not in cycles_of:
            cycles_of[trial_id] = [tuple(row) for row in conn.rows(
                "SELECT instrument_id, side, ts_opened_ns, ts_closed_ns FROM run_cycle WHERE trial_id = %s ORDER BY "
                "seq", (trial_id,))]
        return cycles_of[trial_id]

    def same_path(sha: str, parent: str) -> bool:
        """Whether a passed research run of `sha` trades the cycles (contract, side, opened, closed) of one of
        `parent` on the same inputs, window and configuration: what changed in its source sized the trades and
        changed none of them."""
        load_runs([sha, parent])
        return any(mine["summary"] is not None and mine["key"] == theirs["key"] and mine["summary"] == theirs["summary"]
                   and cycles(mine["trial_id"]) == cycles(theirs["trial_id"])
                   for mine in runs_of[sha] for theirs in runs_of[parent])

    def retune(sha: str) -> bool:
        parent = parent_of[sha]
        return parent is not None and (rules(sha) == rules(parent) or same_path(sha, parent))

    frontier = {sha for item in registrations.values() for sha in item["grid"]}
    while frontier:  # walk each grid candidate up its retunes, reading each level's sources and runs at once
        load([*frontier, *(parent_of[sha] for sha in frontier)])
        differ = [sha for sha in frontier if parent_of[sha] is not None and rules(sha) != rules(parent_of[sha])]
        load_runs([*differ, *(parent_of[sha] for sha in differ)])
        frontier = {parent_of[sha] for sha in frontier if retune(sha)}

    def core_of(sha: str) -> str:
        while retune(sha):
            sha = parent_of[sha]
        return sha
    by_core: dict[str, list[int]] = {}
    for registration_id, item in registrations.items():
        cores = {core_of(sha) for sha in item["grid"]}
        if item["grid"] and all(retune(sha) for sha in item["grid"]) and len(cores) == 1:
            by_core.setdefault(names[cores.pop()], []).append(registration_id)
    found: dict = {"recommended": recommended,
                   "retunes": [{"core": core, "count": len(ids), "registrations": ids} for core, ids in by_core.items()]}
    recommended_sha = sha_of.get(recommended) if recommended else None
    found["approach_changed_through"] = _approach_changed_through(conn, line_id)
    found["gap"] = gap(conn, record, recommended)
    changed = set().union(*(item["duties"] for item in registrations.values()))
    found["untouched_duties"] = sorted(strategies.DUTIES - changed)
    firsts = [(item["grid"][0], parent_of[item["grid"][0]]) for item in registrations.values()
              if parent_of[item["grid"][0]] is not None]
    load([*(sha for pair in firsts for sha in pair), recommended_sha])
    stances: dict[str, dict[str, str]] = {}

    def stance(sha: str) -> dict[str, str]:
        if sha not in stances:
            stances[sha] = strategies.stances_of(texts[sha])
        return stances[sha]
    found["recommended_default_duties"] = None if recommended_sha is None else sorted(
        duty for duty, value in stance(recommended_sha).items() if value == "default")
    found["recent_changed_duties"] = [{"registration_id": registration_id, "changed_duties": item["duties"]}
                                      for registration_id, item in list(registrations.items())[-register.REVIEW_EVERY:]]
    added = removed = 0
    for child, parent in firsts:
        mine, theirs = stance(child), stance(parent)
        added += sum(mine[duty] == "adopted" != theirs.get(duty) for duty in mine)
        removed += sum(theirs[duty] == "adopted" != mine.get(duty) for duty in theirs)
    found["adopted_duties"] = {"added": added, "removed": removed}
    return found
