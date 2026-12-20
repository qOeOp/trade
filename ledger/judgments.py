"""Agent judgments (`ledger.add_judgment`).

A judgment is the Agent's text (recommendation, priority, interpretation or search exposure; the
judgment.kind ENUM) on a research line, based on an exact ledger commit, about named candidates, trials or
research registrations. It cites records and never copies their facts; it is appended, and a
newer judgment of the same kind on the same line supersedes it at most once. A search_exposure stores
`variants`, the variants it assessed without a replay, which the line's multiple-testing reading adds
to its trial count (report.testing.sweeps); a priority recording a decision made for the user stores it
as `decision`. Readers read these fields, never the body. The review cadence is the product's
(registration.REVIEW_EVERY), never a judgment.
"""

from __future__ import annotations

from collections.abc import Mapping
import re

from ledger import db, lines, strategies
from shared.errors import Refusal
from shared.refusals import refuse


DECISIONS = ("approach_change", "line_decision")  # the judgment.decision ENUM
# A priority whose first line names a decision (`Change of approach. ...`) without --decision, or another kind's first
# line opening with one, is refused, so the decision a reader counts is never left in the body alone.
DECISION_NAMED = re.compile(r"\b(?:change of approach|line decision)\b")
CANDIDATE_ROLES = ("recommended", "parent", "control")  # with `about`, the judgment_subject.role ENUM
TARGETS = ("candidate", "trial_id", "registration_id")


def _subjects(subjects, kind: str) -> list[dict]:
    """Each subject with its role; an omitted role follows from the subject's type (ceremony audit B5): on a
    recommendation that names no recommended subject, its one candidate without a role is the recommended one
    (several are ambiguous); any other subject is `about`."""
    normalized, subjects = [], list(subjects or ())
    given = [s for s in subjects if isinstance(s, Mapping)]
    open_candidates = sum(s.get("candidate") is not None and not s.get("role") for s in given)
    named = any(s.get("role") == "recommended" for s in given)
    recommends = kind == "recommendation" and not named
    for subject in subjects:
        if not isinstance(subject, Mapping):
            raise refuse("SUBJECT_UNKNOWN", "a subject must name exactly one candidate, trial or registration")
        targets = [key for key in TARGETS if subject.get(key) is not None]
        if len(targets) != 1 or set(subject) - set(TARGETS) - {"role"}:
            raise refuse("SUBJECT_UNKNOWN", "a subject must name exactly one candidate, trial or registration",
                         expected="{candidate} | {trial_id} | {registration_id}, each with an optional role")
        if recommends and targets == ["candidate"] and not subject.get("role") and open_candidates > 1:
            raise refuse("SUBJECT_ROLE_MISMATCH", "a recommendation names several candidates and none as recommended",
                         expected="role=recommended on the recommended candidate")
        role = subject.get("role") or ("recommended" if targets == ["candidate"] and recommends else "about")
        if role not in (*CANDIDATE_ROLES, "about") or (role in CANDIDATE_ROLES and targets != ["candidate"]):
            raise refuse("SUBJECT_ROLE_MISMATCH", f"role {role!r} does not fit a {targets[0]} subject",
                         expected="recommended | parent | control for candidates, about for any subject")
        normalized.append({"role": role, targets[0]: subject[targets[0]]})
    return normalized


def _check_subject(conn: db.LedgerConnection, subject: dict, line_id: int) -> tuple:
    """(role, source_sha256, trial_id, research_registration_id) of one subject. A trial or registration of another
    line is no subject of this line's judgment (#4982); a trial of no line (explore, precheck) is one of
    any line's."""
    if "candidate" in subject:
        try:
            row = strategies.read_candidate(conn, subject["candidate"])
        except Refusal as exc:
            raise refuse("SUBJECT_UNKNOWN", f"no candidate {subject['candidate']!r}",
                         missing=(str(subject["candidate"]),)) from exc
        return subject["role"], row["source_sha256"], None, None
    if "trial_id" in subject:
        trial_id = subject["trial_id"]
        if not isinstance(trial_id, int) or not conn.rows(
                "SELECT 1 FROM trial WHERE trial_id = %s AND (line_id IS NULL OR line_id = %s)", (trial_id, line_id)):
            raise refuse("SUBJECT_UNKNOWN", f"no trial {trial_id!r} of this line or of no line",
                         missing=(str(trial_id),))
        return subject["role"], None, trial_id, None
    registration = subject["registration_id"]
    if not isinstance(registration, int) or not conn.rows(
            "SELECT 1 FROM research_registration WHERE registration_id = %s AND line_id = %s", (registration, line_id)):
        raise refuse("SUBJECT_UNKNOWN", f"no research registration {registration!r} of this line",
                     missing=(str(registration),))
    return subject["role"], None, None, registration


def check_variants(kind: str, variants) -> None:
    """A search_exposure names its variants, a count of 0 or more; no other kind does."""
    if kind == "search_exposure":
        if type(variants) is not int or variants < 0:
            raise refuse("SEARCH_EXPOSURE_VARIANTS_MISSING", "a search_exposure judgment needs --variants K, K >= 0",
                         missing=("variants",))
    elif variants is not None:
        raise refuse("SEARCH_EXPOSURE_VARIANTS_MISSING", f"--variants belongs to kind search_exposure, not {kind}")


def check_decision(kind: str, decision, body: str) -> None:
    """A decision is one of DECISIONS on a priority; a priority whose first line names one must store it, and a
    judgment of another kind may not open as one."""
    if decision is not None:
        if kind != "priority" or decision not in DECISIONS:
            raise refuse("DECISION_OPENING_INVALID", f"{decision!r} is no decision of a {kind} judgment",
                         expected=" or ".join(DECISIONS) + " on kind priority")
        return
    first = " ".join(body.split("\n", 1)[0].split()).casefold().replace("-", " ")
    found = DECISION_NAMED.search(first)
    if found and (kind == "priority" or found.start() == 0):
        raise refuse("DECISION_OPENING_INVALID", "the first line names a decision the judgment does not store",
                     expected="--decision " + " or ".join(DECISIONS) + " on kind priority", missing=("decision",))


def _is_ancestor(conn: db.LedgerConnection, ancestor: str, descendant: str) -> bool:
    (base,), = conn.rows("SELECT DOLT_MERGE_BASE(%s, %s)", (ancestor, descendant))
    return base == ancestor


def add_judgment(profile: db.LedgerProfile, kind: str, line: str | int, based_on_commit: str, body: str,
                 subjects: list[dict] | None = None, supersedes: int | None = None, op_id: str | None = None,
                 variants: int | None = None, decision: str | None = None) -> dict:
    """Append one judgment and its subjects in one write; the same payload again is a replay."""
    if not body.strip():
        raise refuse("JUDGMENT_BODY_EMPTY", "the judgment body is empty or only blank space", missing=("body",))
    check_variants(kind, variants)
    check_decision(kind, decision, body)
    normalized = _subjects(subjects, kind)
    with db.connect(profile, "writer") as conn:
        try:
            commit = db.resolve_commit(conn, based_on_commit)
        except Refusal as exc:
            raise refuse("COMMIT_NOT_ANCESTOR", f"{based_on_commit!r} is no commit of this ledger",
                         missing=(str(based_on_commit),)) from exc
        record = lines.read_line(conn, line)  # its name or its line_id
        line_id, name = record["line_id"], record["name"]
        payload = {"kind": kind, "line": name, "based_on_commit": commit, "body": body, "variants": variants,
                   "decision": decision, "subjects": normalized, "supersedes": supersedes}

        def checked_subjects(c):
            if not _is_ancestor(c, commit, "HEAD"):
                raise refuse("COMMIT_NOT_ANCESTOR", f"{commit} is not an ancestor of the ledger head")
            line_commit = c.rows("SELECT to_commit FROM dolt_diff_research_line WHERE to_line_id = %s "
                                 "AND diff_type = 'added' LIMIT 1", (line_id,))[0][0]
            if not _is_ancestor(c, line_commit, commit):
                raise refuse("COMMIT_BEFORE_LINE", f"{commit} is older than line {name} ({line_commit})")
            return [_check_subject(c, subject, line_id) for subject in normalized]

        def insert(c, op):
            rows = checked_subjects(c)
            if supersedes is not None:
                old = c.one("SELECT kind, line_id FROM judgment WHERE judgment_id = %s", (supersedes,))
                if (old is None or old["kind"] != kind or old["line_id"] != line_id
                        or c.rows("SELECT 1 FROM judgment WHERE supersedes = %s", (supersedes,))):
                    raise refuse("SUPERSEDES_INVALID", f"judgment {supersedes} cannot be superseded by this one",
                                 missing=(str(supersedes),))
            c.rows("INSERT INTO judgment (kind, line_id, based_on_commit, body, variants, decision, supersedes, "
                   "op_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                   (kind, line_id, commit, body, variants, decision, supersedes, op))
            (judgment_id,), = c.rows("SELECT LAST_INSERT_ID()")
            if rows:
                c.many("INSERT INTO judgment_subject (judgment_id, seq, role, source_sha256, trial_id, "
                       "research_registration_id) VALUES (%s, %s, %s, %s, %s, %s)",
                       [(judgment_id, seq, *row) for seq, row in enumerate(rows, start=1)])
            return {"judgment_id": judgment_id}

        def replay(c, row):
            stored = c.dicts("SELECT s.role, c.strategy_id, c.revision, s.trial_id, s.research_registration_id "
                             "FROM judgment_subject s LEFT JOIN candidate c ON c.source_sha256 = s.source_sha256 "
                             "WHERE s.judgment_id = %s ORDER BY s.seq", (row["judgment_id"],))
            stored_subjects = [{"role": item["role"], **(
                {"candidate": f"{item['strategy_id']}@{item['revision']}"} if item["strategy_id"] is not None else
                {"trial_id": item["trial_id"]} if item["trial_id"] is not None else
                {"registration_id": item["research_registration_id"]})} for item in stored]
            original = {"kind": row["kind"], "line": lines.read_line(c, row["line_id"])["name"],
                        "based_on_commit": row["based_on_commit"], "body": row["body"],
                        "variants": row["variants"], "decision": row["decision"], "subjects": stored_subjects, "supersedes": row["supersedes"]}
            if original != payload:
                raise refuse("OP_ID_CONFLICT", f"operation {row['op_id']} already names another judgment",
                             missing=(row["op_id"],))
            return {"judgment_id": row["judgment_id"]}

        written = db.write(conn, "add_judgment", payload, "judgment", insert, replay, op_id=op_id)
    return {"judgment_id": written["record"]["judgment_id"], "ledger_commit": written["commit"],
            "replayed": written["replayed"]}
