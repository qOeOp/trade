"""Candidates (`ledger.check_source`, `ledger.publish_candidate`, `ledger.read_candidate`).

A candidate is the exact bytes of one single-file strategy; its identity is the ledger-derived
content hash, `strategy_id@revision` is only its reference name, and a parent with a difference
is its lineage edge. Publishing parses the source without executing it, checks its file header's 27 duty lines
(`check_header`) and that it names the Paper recovery protocol (`unnamed_recovery`), and never reads any run's results: a losing or insignificant candidate may be a parent like any
other.
"""

from __future__ import annotations

import ast
import hashlib
import os
from pathlib import Path
import re

from ledger import db
from shared.refusals import refuse


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")
MAX_SOURCE_BYTES = 8 * 1024 * 1024  # uncalibrated example value
NOTE_LIMIT = 2000

# The duty IDs; their titles are the duty directory's (research-round references/duty-directory.md).
DUTIES = frozenset(("A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "D1", "D2", "E1", "E2", "E3", "E4", "F1", "F2", "F3",
                    "F4", "F5", "G1", "G2", "G3", "H1", "H2", "H3", "I1", "I2"))
HARD_CONTRACTS = frozenset(("E1", "E4", "F5", "H2"))  # never `not applicable`
STANCES = ("adopted", "default", "not applicable")
_HEADER_LINE = re.compile(r"\s*([A-I][1-5])\s")
# What a source must name to declare Paper recovery as the runner checks it (engine.paper_session.declares_recovery).
RECOVERY_NAMES = ("PAPER_RECOVERY", "on_save", "on_load")


def check_source(source: bytes, entry_class: str) -> None:
    """Parse without executing: nonempty UTF-8 Python with exactly one top-level `entry_class`."""
    if not isinstance(source, bytes) or not source or len(source) > MAX_SOURCE_BYTES:
        raise refuse("SOURCE_SIZE", f"the source must be 1 to {MAX_SOURCE_BYTES} bytes",
                     expected=f"bytes, 1..{MAX_SOURCE_BYTES}")
    if not isinstance(entry_class, str) or not entry_class.isidentifier():
        raise refuse("ENTRY_CLASS_INVALID", f"{entry_class!r} is not a Python identifier")
    try:
        tree = ast.parse(source.decode("utf-8"), filename="<strategy>")
        compile(tree, "<strategy>", "exec")
    except (UnicodeDecodeError, SyntaxError, ValueError) as exc:
        raise refuse("SOURCE_SYNTAX", f"the source is not valid UTF-8 Python ({type(exc).__name__})") from exc
    found = sum(isinstance(node, ast.ClassDef) and node.name == entry_class for node in tree.body)
    if found != 1:
        raise refuse("ENTRY_CLASS_NOT_UNIQUE", f"{found} top-level classes are named {entry_class}",
                     expected="exactly one")


def header_lines(source: bytes) -> dict[str, str]:
    """A strategy file's duty lines by duty ID, as written: the first line of its module docstring that starts
    with each ID."""
    found: dict[str, str] = {}
    for line in (ast.get_docstring(ast.parse(source), clean=False) or "").splitlines():
        match = _HEADER_LINE.match(line)
        if match and match[1] in DUTIES:
            found.setdefault(match[1], line)
    return found


def _stance(line: str) -> str:
    return line.partition("|")[0].rpartition(":")[2].strip()


def stances_of(source: bytes) -> dict[str, str]:
    """The stance each duty line of a strategy file's header states (header_lines), by duty ID, as written."""
    return {duty: _stance(line) for duty, line in header_lines(source).items()}


def unnamed_recovery(source: bytes) -> list[str]:
    """The names of RECOVERY_NAMES the source never writes, as an identifier or a string. The runner's verdict
    (engine.paper_session.declares_recovery) needs the class loaded, which only the runtime image may do. A source
    missing any of these names fails it short of building the name from pieces: the source check refuses getattr,
    setattr, vars, exec and dunders (engine.load.source_findings). A source naming all three may still fail it, which
    its run's `started` line says (`recovery_declared`)."""
    named: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            named.add(node.id)
        elif isinstance(node, ast.Attribute):
            named.add(node.attr)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            named.add(node.name)
        elif isinstance(node, ast.alias):
            named.add(node.asname or node.name)
        elif isinstance(node, ast.keyword) and node.arg:
            named.add(node.arg)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            named.add(node.value)
    return [name for name in RECOVERY_NAMES if name not in named]



def check_header(source: bytes) -> None:
    """The file header holds a line for each of the 27 duties, `ID title: stance | reason | source label` (the
    template `candidate new` writes), its stance one of STANCES and a hard contract's never `not applicable`."""
    lines = header_lines(source)
    missing = sorted(DUTIES - lines.keys())
    if missing:
        raise refuse("DUTY_HEADER_INVALID", "the file header has no duty line for " + ", ".join(missing),
                     missing=tuple(missing))
    stances = {duty: _stance(line) for duty, line in lines.items()}
    invalid = sorted(duty for duty, stance in stances.items()
                     if stance not in STANCES or (duty in HARD_CONTRACTS and stance == "not applicable"))
    if invalid:
        raise refuse("DUTY_HEADER_INVALID", "these duty lines have no valid stance (" + ", ".join(STANCES)
                     + "; E1, E4, F5 and H2 never not applicable): " + ", ".join(invalid),
                     expected="ID title: stance | reason | source label")


def parse_ref(ref) -> tuple[str, int]:
    strategy_id, _, revision = ref.partition("@") if isinstance(ref, str) else ("", "", "")
    if not ID.fullmatch(strategy_id) or not (revision.isascii() and revision.isdigit()) or int(revision) < 1 or revision != str(int(revision)):
        raise refuse("BAD_REF", f"a candidate reference is strategy_id@N with N >= 1, got {ref!r}",
                     expected="strategy_id@revision")
    return strategy_id, int(revision)


def name(row: dict) -> str:
    """A candidate row's reference name `strategy_id@revision`."""
    return f"{row['strategy_id']}@{row['revision']}"


def read_candidate(conn: db.LedgerConnection, ref: str) -> dict:
    """The candidate row of `ref` on the connection's version, its source hash recomputed."""
    strategy_id, revision = parse_ref(ref)
    row = conn.one("SELECT * FROM candidate WHERE strategy_id = %s AND revision = %s", (strategy_id, revision))
    if row is None:
        raise refuse("UNKNOWN_CANDIDATE", f"no candidate {ref} on this ledger version", missing=(ref,))
    return _checked(row, ref)


def read_runnable(conn: db.LedgerConnection, ref: str) -> dict:
    """The candidate row of `ref` (read_candidate) whose source a run can load (check_source): what Paper and Live
    start from."""
    found = read_candidate(conn, ref)
    check_source(found["source"], found["entry_class"])
    return found


def export_source(profile: db.LedgerProfile, ref: str, target: Path, at: str | None = None) -> dict:
    """Write the source bytes of `ref` at ledger version `at` (default: the research head) to the new file `target`,
    reread against its content hash (a mismatch removes it: LEDGER_CORRUPT)."""
    with db.read_as_of(profile, at) as conn:
        row = read_candidate(conn, ref)
        commit = conn.resolved_commit
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(row["source"])
    if hashlib.sha256(target.read_bytes()).hexdigest() != row["source_sha256"]:
        target.unlink(missing_ok=True)
        raise refuse("LEDGER_CORRUPT", f"{target} does not reread to the source hash of {ref}", missing=(ref,))
    return {"source_sha256": row["source_sha256"], "path": str(target), "bytes": len(row["source"]),
            "ledger_commit": commit}


def candidate_by_sha(conn: db.LedgerConnection, sha: str) -> dict:
    """The candidate row whose content hash is `sha`, its source hash recomputed."""
    row = conn.one("SELECT * FROM candidate WHERE source_sha256 = %s", (sha,))
    if row is None:
        raise refuse("UNKNOWN_CANDIDATE", f"no candidate with source {sha} on this ledger version", missing=(sha,))
    return _checked(row, name(row))


def _checked(row: dict, ref: str) -> dict:
    row["source"] = bytes(row["source"])
    if hashlib.sha256(row["source"]).hexdigest() != row["source_sha256"]:
        raise refuse("LEDGER_CORRUPT", f"the stored source of {ref} differs from its content hash", missing=(ref,))
    return row


def _note(value, name: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > NOTE_LIMIT:
        raise refuse("NOTE_INVALID", f"{name} must be nonempty text of at most {NOTE_LIMIT} characters",
                     missing=(name,))


def publish_candidate(profile: db.LedgerProfile, source: bytes, strategy_id: str, entry_class: str,
                      description: str, parent: str | None = None, difference: str | None = None,
                      op_id: str | None = None) -> dict:
    """Publish one source as a candidate in one commit; the same payload again is a replay."""
    if not isinstance(strategy_id, str) or not ID.fullmatch(strategy_id):
        raise refuse("INVALID_ID", f"invalid strategy ID {strategy_id!r}", expected="[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
    check_source(source, entry_class)
    check_header(source)
    if unnamed := unnamed_recovery(source):
        raise refuse("PAPER_RECOVERY_UNDECLARED", f"the source does not declare Paper recovery (it never names "
                     f"{', '.join(unnamed)}): every candidate carries it from its first version",
                     missing=tuple(unnamed))
    _note(description, "description")
    if difference is not None:
        _note(difference, "difference")
    if (parent is None) != (difference is None):
        raise refuse("LINEAGE_INCOMPLETE", "a parent and its difference go together",
                     missing=("difference",) if difference is None else ("parent",))
    sha = hashlib.sha256(source).hexdigest()
    payload = {"strategy_id": strategy_id, "source_sha256": sha, "entry_class": entry_class, "description": description,
               "parent": parent, "difference": difference}

    def insert(conn, op):
        parent_sha = read_candidate(conn, parent)["source_sha256"] if parent is not None else None
        existing = conn.one("SELECT strategy_id, revision FROM candidate WHERE source_sha256 = %s", (sha,))
        if existing:
            ref = name(existing)
            raise refuse("SOURCE_EXISTS", f"these exact bytes are already candidate {ref}", expected=ref)
        (latest,), = conn.rows("SELECT MAX(revision) FROM candidate WHERE strategy_id = %s", (strategy_id,))
        revision = (latest or 0) + 1
        conn.rows("INSERT INTO candidate (strategy_id, revision, source, entry_class, description, "
                  "parent_source_sha256, difference, op_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                  (strategy_id, revision, source, entry_class, description, parent_sha, difference, op))
        return {"candidate": f"{strategy_id}@{revision}", "source_sha256": sha}

    def replay(conn, row):
        stored_parent = (name(candidate_by_sha(conn, row["parent_source_sha256"]))
                         if row["parent_source_sha256"] is not None else None)
        stored = {"strategy_id": row["strategy_id"], "source_sha256": row["source_sha256"],
                  "entry_class": row["entry_class"], "description": row["description"], "parent": stored_parent,
                  "difference": row["difference"]}
        if stored != payload:
            raise refuse("OP_ID_CONFLICT", f"operation {row['op_id']} already names another candidate",
                         missing=(row["op_id"],))
        return {"candidate": f"{row['strategy_id']}@{row['revision']}", "source_sha256": row["source_sha256"]}

    with db.connect(profile, "writer") as conn:
        written = db.write(conn, "publish_candidate", payload, "candidate", insert, replay, op_id=op_id)
    return {**written["record"], "replayed": written["replayed"], "ledger_commit": written["commit"]}
