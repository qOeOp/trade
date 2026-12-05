"""The line's iteration (`report.iteration`, `research state`'s `iteration`): what research-round counts before a
registration or a change of approach (its retune cap, its change of approach and the duties it lists then), read from
the candidates' sources, the registration bodies, the runs and the judgments at the commit read. Nothing is stored,
scored or refused.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping

from ledger import db, judgments, lines, strategies
from registration import availability, precheck, register
from report import candidates as report_candidates, measures, splits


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
    them is a retune (research-round). A rule written as another string, a flag or a new name is a rule; a sizing
    change written as code reads as a rule change."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(_Numbers().visit(tree))


def shortfalls(facts: Mapping, targets: Mapping) -> tuple[float, float, float] | None:
    """A run's gap to the targets (research-round): the shortfall of its worst development year (splits.dev_years;
    its annual return for a window of one year or less) below the annual target, of its MARK maximum drawdown
    above the drawdown target and of its annual return below the annual target, each zero once met; None when one
    is missing."""
    measured = measures.derive_measures(facts, wanted=("annual_return", "mark_max_drawdown"))
    years = splits.dev_years(facts)
    annual = measured["annual_return"]["value"]
    worst = years["worst_year_return"] if years else annual
    drawdown = measured["mark_max_drawdown"]["value"]
    if worst is None or drawdown is None or annual is None:
        return None
    return (max(targets["annual_return"] - worst, 0.0), max(drawdown - targets["max_drawdown"], 0.0),
            max(targets["annual_return"] - annual, 0.0))


def narrows(gap: tuple[float, float, float] | None, reference: tuple[float, float, float]) -> bool:
    """Whether a run's gap narrows the reference: the worst-year or the drawdown shortfall shrinks and no shortfall
    widens, the annual return's included (a de-leveraged run shrinking a losing worst year narrows nothing)."""
    return gap is not None and all(mine <= theirs for mine, theirs in zip(gap, reference, strict=True)) \
        and any(mine < theirs for mine, theirs in zip(gap[:2], reference[:2], strict=True))


def _gap_reading(conn: db.LedgerConnection, record: Mapping, recommended: str | None, targets: Mapping | None,
                 through: int | None) -> dict:
    """The recommended candidate's gap and how many of the line's sealed research runs since it last narrowed.

    The reference is the gap of the recommended candidate's latest passed research run with economic evidence on
    the line's development window; each later such run that narrows it (narrows) becomes the reference. Counted are
    the line's sealed research runs (any status: one without economic evidence never narrows) after the reference
    run and after `through`, the newest trial a `Change of approach.` priority judgment names."""
    found: dict = {"reference_trial": None, "worst_year_shortfall": None, "drawdown_shortfall": None,
                   "runs_without_narrowing": None, "null_reason": None}
    if recommended is None or targets is None:
        found["null_reason"] = "no recommendation" if recommended is None else "no targets in force"
        return found
    strategy_id, _, revision = recommended.rpartition("@")
    own = [trial_id for (trial_id,) in conn.rows(
        "SELECT r.trial_id FROM run r JOIN trial t ON t.trial_id = r.trial_id JOIN candidate c ON c.source_sha256 = "
        "t.source_sha256 WHERE t.purpose = 'research' AND r.status = 'passed' AND t.line_id = %s AND c.strategy_id = %s "
        "AND c.revision = %s ORDER BY r.trial_id", (record["line_id"], strategy_id, int(revision)))]
    passed, _ = (report_candidates.passed_research_runs(conn, availability.check_identity(), precheck.review_records(conn),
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
        gap = shortfalls(facts, targets)
        if trial_id == start["trial_id"]:
            reference = gap
        elif reference is not None and narrows(gap, reference):
            reference_trial, reference = trial_id, gap
    if reference is None:
        found.update(reference_trial=reference_trial,
                     null_reason="the recommended run's annual return, worst year or MARK drawdown is missing")
        return found
    since = max(reference_trial, through or 0)
    (runs,), = conn.rows("SELECT COUNT(*) FROM run r JOIN trial t ON t.trial_id = r.trial_id WHERE t.purpose = "
                         "'research' AND t.line_id = %s AND r.trial_id > %s", (record["line_id"], since))
    found.update(reference_trial=reference_trial, worst_year_shortfall=reference[0], drawdown_shortfall=reference[1],
                 runs_without_narrowing=int(runs))
    return found


def iteration(conn: db.LedgerConnection, record: Mapping, recommended: str | None, targets: Mapping | None) -> dict:
    """What the line's search has repeated or left alone, at the commit `conn` reads (research-round's counts):

    - `retunes`: per core with a retune on the line, as {core, count, registrations}: the line's registrations
      (retries left out) whose every grid candidate is a retune of its parent (rules_of equal) with that core (the
      nearest ancestor whose change is no retune; a root is a core). A sizing change written as code reads as a rule
      change, so a count is a floor.
    - `gap` (_gap_reading): the recommended candidate's gap and `runs_without_narrowing`, after
      `approach_changed_through` (the newest trial a `Change of approach.` priority judgment names, superseded ones
      included).
    - `untouched_duties`: the duties no registration of the line names in changed_duties; `recommended_default_duties`:
      those the recommended candidate's header states `default`.
    - `recent_changed_duties`: the changed_duties of the line's last REVIEW_EVERY registrations (retries left out).
    - `adopted_duties`: over the line's derived registrations (retries left out), how many duties the first grid
      candidate's header turns `adopted` from its parent's (`added`) and turns from `adopted` (`removed`).

    Candidate, registration and subject rows are read once; sources only of the grid candidates and their ancestors up
    to their cores, the recommended candidate and each registration's first grid candidate's parent, each parsed
    once."""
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

    def retune(sha: str) -> bool:
        return parent_of[sha] is not None and rules(sha) == rules(parent_of[sha])

    frontier = {sha for item in registrations.values() for sha in item["grid"]}
    while frontier:  # walk each grid candidate up its retunes, reading each level's sources at once
        load([*frontier, *(parent_of[sha] for sha in frontier)])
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
    (through,), = conn.rows("SELECT MAX(s.trial_id) FROM judgment j JOIN judgment_subject s ON s.judgment_id = "
                            "j.judgment_id WHERE j.line_id = %s AND j.kind = 'priority' AND LEFT(j.body, %s) = %s",
                            (line_id, len(judgments.DECISION_OPENINGS[0]), judgments.DECISION_OPENINGS[0]))
    found["approach_changed_through"] = through
    found["gap"] = _gap_reading(conn, record, recommended, targets, through)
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
