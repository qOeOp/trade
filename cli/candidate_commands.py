"""The Agent's records of strategies and reasoning: candidate, evidence and judgment."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
from importlib.resources import files
import os
from pathlib import Path
import re
import shutil
import tempfile

from cli.common import (AT, CANDIDATE, LEDGER, OP_ID, OUTPUT, _new_temporary, _regular_file, command, option,
                        research_profile)
from cli.strategy_stub import STRATEGY_STUB, STUB_NAMES
from ledger import db, evidence, judgments, strategies
from shared import paths
from shared.errors import Refusal
from shared.refusals import refuse


NOUNS = {"candidate": "candidates", "evidence": "Agent evidence bundles", "judgment": "Agent judgments"}
TEMPLATES = files("cli").joinpath("templates")
WORKDIR_TEMPLATE, HEADER_TEMPLATE = "workdir-agents.md", "strategy-header.md"


# candidate

def _workdir_notes(directory: Path, candidate: str) -> list[str]:
    """AGENTS.md (the packaged workdir template with the candidate filled in) and strategy-header.md
    (its file header template, verbatim) beside a working copy; the names written."""
    written = []
    for name, target in ((WORKDIR_TEMPLATE, "AGENTS.md"), (HEADER_TEMPLATE, HEADER_TEMPLATE)):
        text = TEMPLATES.joinpath(name).read_text(encoding="utf-8")
        if name == WORKDIR_TEMPLATE:
            text = text.replace("<strategy_id@revision>", candidate)
        (directory / target).write_text(text, encoding="utf-8")
        written.append(target)
    return written


def _require_absent(source: Path, candidate: str) -> None:
    """PATH_EXISTS unless the source file and the notes beside it are all new; `expected` names a free --output."""
    for target in (source, source.parent / "AGENTS.md", source.parent / HEADER_TEMPLATE):
        if os.path.lexists(target):
            # a sibling of the used working directory (or a child of the temporary root it is in), never inside it
            base = source.parent.parent if paths.is_temporary(source.parent) else source.parent
            name = re.sub(r"[^A-Za-z0-9_-]", "-", candidate)
            free, n = base / name, 1
            while os.path.lexists(free):
                n += 1
                free = base / f"{name}-{n}"
            raise refuse("PATH_EXISTS", f"{target} already exists; candidate export needs a fresh working directory "
                         "for its source, candidate-specific AGENTS.md and strategy-header.md",
                         missing=(str(target),), expected=f"--output {free / source.name}")


def candidate_publish(args):
    """One single-file UTF-8 source as a candidate, a root without --parent."""
    source = _regular_file(args.file)
    published = strategies.publish_candidate(research_profile(args), source, args.strategy_id, args.entry_class,
                                             args.description, args.parent, args.difference, args.op_id)
    return {"candidate": published["candidate"], "source_sha256": published["source_sha256"], "parent": args.parent,
            "ledger_commit": published["ledger_commit"],
            "replayed": published["replayed"]}


def _candidate_record(conn: db.LedgerConnection, row: Mapping, commit: str) -> dict:
    parent = (strategies.name(strategies.candidate_by_sha(conn, row["parent_source_sha256"]))
              if row.get("parent_source_sha256") else None)
    return {"candidate": f"{row['strategy_id']}@{row['revision']}", "strategy_id": row["strategy_id"],
            "revision": row["revision"], "source_sha256": row["source_sha256"], "entry_class": row["entry_class"],
            "description": row["description"], "parent": parent,
            "difference": row["difference"], "created_at": row["created_at"], "ledger_commit": commit}


def candidate_show(args):
    """The candidate record at a ledger version, without its source bytes."""
    strategies.parse_ref(args.candidate)
    with db.read_as_of(research_profile(args), args.at) as conn:
        return _candidate_record(conn, strategies.read_candidate(conn, args.candidate), conn.resolved_commit)


def candidate_export(args):
    """The source bytes to a new file under the temporary root, with the working directory notes beside it."""
    candidate = args.candidate
    _require_absent(paths.temporary_path(args.output, require_new=False), candidate)
    target = _new_temporary(args.output)
    with db.read_as_of(research_profile(args), args.at) as conn:
        row = strategies.read_candidate(conn, candidate)
        commit = conn.resolved_commit
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(row["source"])
    if hashlib.sha256(target.read_bytes()).hexdigest() != row["source_sha256"]:
        target.unlink(missing_ok=True)
        raise refuse("LEDGER_CORRUPT", f"{target} does not reread to the source hash of {candidate}",
                     missing=(candidate,))
    return {"candidate": candidate, "source_sha256": row["source_sha256"], "path": str(target),
            "bytes": len(row["source"]), "ledger_commit": commit, "notes": _workdir_notes(target.parent, candidate)}


def _header_block(template: str) -> str:
    """The docstring in strategy-header.md's text block, quotes included: the header a new source fills in."""
    block = template.split("```text\n", 1)[1].split("\n```", 1)[0].strip()
    assert block.startswith('"""') and block.endswith('"""')  # the packaged template's shape
    return block


def candidate_new(output: str, strategy_id: str, entry_class: str) -> dict:
    """candidate new: a strategy scaffold in a new temporary directory; writes no ledger."""
    directory = _new_temporary(output)
    header = _header_block(TEMPLATES.joinpath(HEADER_TEMPLATE).read_text(encoding="utf-8"))
    stub = STRATEGY_STUB.format(header=header, entry_class=entry_class)
    try:  # a keyword, a spelling Python reads as another name, or a name the stub's code reads (it would rebind it)
        if entry_class in STUB_NAMES:
            raise Refusal("ENTRY_CLASS_INVALID", entry_class)
        strategies.check_source(stub.encode(), entry_class)
    except Refusal:
        raise refuse("ENTRY_CLASS_INVALID", f"{entry_class!r} is not a free Python class name") from None
    directory.mkdir(mode=0o700, parents=True)
    (directory / "strategy.py").write_text(stub, encoding="utf-8")
    notes = _workdir_notes(directory, f"{strategy_id}@<revision>")
    return {"output": str(directory), "files": ["strategy.py", *notes]}


def _candidate_new(args):
    return candidate_new(args.output, args.strategy_id, args.entry_class)


def candidate_list(args):
    """Every candidate with its lineage and registration attempts (report.candidates)."""
    from report import candidates
    return candidates.candidates(research_profile(args), args.at)


# evidence

def evidence_add(args):
    """An Agent evidence bundle of files and an optional note (note.md)."""
    with db.connect(research_profile(args), "writer") as conn:
        if not args.files and not args.note:
            raise refuse("EMPTY_EVIDENCE", "an evidence bundle needs files or a note", missing=("--file", "--note"))
        work = None
        sources = [Path(item) for item in args.files or ()]
        try:
            if args.note:
                work = Path(tempfile.mkdtemp(prefix="evidence-note-"))
                (work / "note.md").write_text(args.note, encoding="utf-8")
                sources.append(work / "note.md")
            added = evidence.add_bundle(conn, args.bundle, sources, args.op_id)
        finally:
            if work is not None:
                shutil.rmtree(work, ignore_errors=True)
    return {"bundle": added["bundle"], "files": added["files"], "write_status": added["write_status"],
            "ledger_commit": added["ledger_commit"]}


def evidence_export(args):
    """A bundle's files, each hash recomputed, into a new temporary directory."""
    target = _new_temporary(args.output)
    with db.read_as_of(research_profile(args), args.at) as conn:
        loaded = evidence.load_bundle(conn, args.bundle)
        commit = conn.resolved_commit
    listed = []
    for name, data in sorted(loaded["files"].items()):
        path = target / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(data)
        listed.append({"name": name, "sha256": loaded["digests"][name], "bytes": len(data)})
    if not listed:
        target.mkdir(mode=0o700, parents=True)
    return {"bundle": args.bundle, "at_commit": commit, "path": str(target), "files": listed}


# judgments

SUBJECT_FORM = "role=ROLE,candidate=ID@N | [role=about,]trial=N | [role=about,]registration=N"
SUBJECT_ROLES_HELP = (" | ".join(judgments.CANDIDATE_ROLES) + " name a candidate; "
                      "about names a candidate, trial or registration, and a trial or registration may omit it")


def _subject(text: str) -> dict:
    found = {}
    for part in text.split(","):
        key, sep, value = part.partition("=")
        if not sep or not key.strip() or not value.strip():
            raise refuse("USAGE_ERROR", f"--subject {text!r} is not {SUBJECT_FORM} ({SUBJECT_ROLES_HELP})")
        found[key.strip()] = value.strip()
    subject: dict[str, str | int | None] = {"role": found.pop("role", None)}
    for key, target in (("candidate", "candidate"), ("trial", "trial_id"), ("registration", "registration_id")):
        if key in found:
            value = found.pop(key)
            if target != "candidate" and not (value.isascii() and value.isdigit()):
                raise refuse("USAGE_ERROR", f"--subject {key}={value!r} is not an ID")
            subject[target] = int(value) if target != "candidate" else value
    if found:
        raise refuse("USAGE_ERROR", f"--subject has unknown keys {sorted(found)}; the form is {SUBJECT_FORM}")
    return subject


def judgment_add(args):
    """One judgment (body from a UTF-8 file) and its subjects."""
    profile = research_profile(args)
    data = _regular_file(args.body, "JUDGMENT_BODY_UNREADABLE")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise refuse("JUDGMENT_BODY_UNREADABLE", f"{args.body} is not UTF-8", missing=(args.body,)) from exc
    return judgments.add_judgment(profile, args.kind, args.line, args.based_on, text,
                                  [_subject(item) for item in args.subjects or ()], args.supersedes, args.op_id)


COMMANDS = [
    command(candidate_publish, "candidate", "publish", "publish one single-file source as a candidate", (
        "--file (a regular UTF-8 Python file, parsed and compiled, never run); the parent and existing candidates "
        "(writer, head)",
        "one candidate row (revision = the strategy ID's highest + 1); the same strategy ID, source, entry class "
        "and parent again is a replay returning the stored record",
        "candidate, source_sha256, parent, ledger_commit, replayed",
        "SOURCE_EXISTS (these bytes are already a candidate); SOURCE_SYNTAX, SOURCE_SIZE; ENTRY_CLASS_NOT_UNIQUE "
        "(not exactly one top-level class of that name); DUTY_HEADER_INVALID (the header lacks one of the 27 duty "
        "lines or a valid stance); LINEAGE_INCOMPLETE (--parent and --difference go "
        "together); UNKNOWN_CANDIDATE, BAD_REF (parent); OP_ID_CONFLICT"), LEDGER,
         option("--file", required=True, help="the UTF-8 strategy source file"),
         option("--strategy-id", required=True, help="strategy ID; a new one starts at revision 1"),
         option("--entry-class", required=True, help="the entry class name in the file"),
         option("--description", required=True, help="one line on what the candidate does"),
         option("--parent", help="parent candidate as ID@N (omit for a root)"),
         option("--difference", help="what changed from the parent"), OP_ID),
    command(candidate_show, "candidate", "show", "a candidate record without its source", (
        "the candidate at --at (reader); its source hash is recomputed",
        "nothing",
        "candidate, strategy_id, revision, source_sha256, entry_class, description, parent, "
        "difference, created_at, ledger_commit",
        "BAD_REF (not ID@N); UNKNOWN_CANDIDATE; INVALID_REF, UNKNOWN_REF (--at); LEDGER_CORRUPT (source does not match its "
        "hash)"), LEDGER, CANDIDATE, AT),
    command(candidate_export, "candidate", "export", "a candidate's source as a temporary working copy", (
        "the candidate's source at --at (reader); the packaged working directory templates",
        "the source file (--output, new, under the temporary root) and AGENTS.md and strategy-header.md beside "
        "it; no ledger write",
        "candidate, source_sha256, path, bytes, ledger_commit, notes (files written)",
        "NOT_TEMPORARY_PATH; PATH_EXISTS (the source, AGENTS.md or strategy-header.md exists); "
        "UNKNOWN_CANDIDATE, BAD_REF; INVALID_REF, UNKNOWN_REF (--at); LEDGER_CORRUPT (the file does not reread to the source hash)"), LEDGER,
         CANDIDATE,
         option("--output", required=True,
                help="new source file under the temporary root, in a fresh candidate working directory; "
                     "AGENTS.md and strategy-header.md beside it must also be absent"),
         AT),
    command(_candidate_new, "candidate", "new", "a strategy scaffold in a new temporary directory", (
        "the packaged strategy header template; no database",
        "a new directory under the temporary root with strategy.py (an entry class stub), AGENTS.md and "
        "strategy-header.md; no ledger",
        "output, files",
        "NOT_TEMPORARY_PATH; PATH_EXISTS; ENTRY_CLASS_INVALID (not a free Python class name)"),
         OUTPUT, option("--strategy-id", required=True, help="strategy ID for the file header"),
         option("--entry-class", default="Strategy1", help="entry class name (default: Strategy1)")),
    command(candidate_list, "candidate", "list", "every candidate with its registration attempts", (
        "candidates, research trials of registration grid points, runs and source reviews at --at (reader); each "
        "run's economic evidence availability",
        "nothing",
        "ledger_commit, checker, candidates [{strategy_id, revision, source_sha256, entry_class, "
        "description, parent_source_sha256, parent, difference, created_at, attempts "
        "[{registration_id, trial_id, run_status, availability}], valid_evidence}]; large",
        "INVALID_REF, UNKNOWN_REF (--at); a run whose records do not verify is listed as unavailable, not refused"), LEDGER, AT),
    command(evidence_add, "evidence", "add", "append an evidence bundle", (
        "--file paths (a directory is walked; links refused) and --note (stored as note.md)",
        "one evidence bundle and its files (writer); the same name and content again is a replay",
        "bundle, files {path: sha256}, write_status (written or replayed), ledger_commit",
        "EMPTY_EVIDENCE (no files or note, or an empty file); BUNDLE_EXISTS; RESERVED_BUNDLE (a product "
        "namespace: lifecycle-*, trial-N-*); "
        "INVALID_EVIDENCE_PATH; MEDIA_NOT_KEPT (video or audio); EVIDENCE_TOO_LARGE (a file over 64 MiB)"), LEDGER,
         option("--bundle", required=True, help="new bundle name"),
         option("--file", action="append", dest="files", default=[], help="a file to add (repeatable)"),
         option("--note", help="text stored as note.md"), OP_ID),
    command(evidence_export, "evidence", "export", "a bundle's files into a new temporary directory", (
        "any bundle at --at (reader), product namespaces included; every hash is recomputed",
        "the bundle's files into a new directory under the temporary root; no ledger write",
        "bundle, at_commit, path, files [{name, sha256, bytes}]",
        "NOT_TEMPORARY_PATH; PATH_EXISTS; UNKNOWN_BUNDLE; INVALID_REF, UNKNOWN_REF (--at); LEDGER_CORRUPT (a file does not match its hash)"), LEDGER,
         option("--bundle", required=True, help="bundle name"), OUTPUT, AT),
    command(judgment_add, "judgment", "add", "append one judgment", (
        "--body (a regular UTF-8 file); the line, subjects and superseded judgment (writer, head)",
        "one judgment row and its subject rows; the same content again is a replay",
        "judgment_id, ledger_commit, replayed",
        "JUDGMENT_BODY_EMPTY (a blank body); LINE_UNKNOWN; COMMIT_NOT_ANCESTOR (--based-on is not an ancestor of the "
        "head); COMMIT_BEFORE_LINE; SUPERSEDES_INVALID (missing, another kind or line, or already superseded); "
        "SEARCH_EXPOSURE_VARIANTS_MISSING (a search_exposure body whose first line is not `Evaluated variants: K`); "
        "SUBJECT_UNKNOWN, SUBJECT_ROLE_MISMATCH"), LEDGER,
         option("--kind", required=True, help="recommendation, priority, interpretation or search_exposure"),
         option("--line", required=True, help="research line name (its slug)"),
         option("--based-on", required=True, help="the ledger commit the judgment reads"),
         option("--body", required=True, help="UTF-8 text file of at most 65,535 bytes"),
         option("--subject", action="append", dest="subjects", default=[],
                help=f"{SUBJECT_FORM} (repeatable; {SUBJECT_ROLES_HELP})"),
         option("--supersedes", type=int, help="the judgment ID this one replaces"), OP_ID,
         epilog="A judgment binds to a line, its subjects and the --based-on commit and is never edited. --supersedes "
                "corrects the same conclusion; an independent conclusion is a new judgment, and both stay readable "
                "(research state --history)."),
]
