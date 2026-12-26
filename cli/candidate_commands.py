"""The Agent's records of strategies and reasoning: candidate, evidence and judgment."""

from __future__ import annotations

from collections.abc import Mapping
import contextlib
from importlib.resources import files
import os
from pathlib import Path
import re
import shutil
import tempfile

from cli.common import (AT, CANDIDATE, LEDGER, OUTPUT, _new_temporary, _regular_file, command, option,
                        research_profile)
from cli.strategy_stub import STRATEGY_STUB, STUB_NAMES
from ledger import db, evidence, judgments, lines, strategies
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
                                             args.description, args.parent, args.difference)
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
    exported = strategies.export_source(research_profile(args), candidate, target, args.at)
    return {"candidate": candidate, **exported, "notes": _workdir_notes(target.parent, candidate)}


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
    if not args.file and not args.note:
        raise refuse("EMPTY_EVIDENCE", "an evidence bundle needs files or a note", missing=("--file", "--note"))
    with db.connect(research_profile(args), "writer") as conn:
        work = None
        sources = [Path(item) for item in args.file or ()]
        try:
            if args.note:
                work = Path(tempfile.mkdtemp(prefix="evidence-note-"))
                (work / "note.md").write_text(args.note, encoding="utf-8")
                sources.append(work / "note.md")
            added = evidence.add_bundle(conn, args.bundle, sources)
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

SUBJECT_FORM = "[role=ROLE,]candidate=ID@N | [role=about,]trial=N | [role=about,]registration=N"
SUBJECT_ROLES_HELP = (" | ".join(judgments.CANDIDATE_ROLES) + " name a candidate; about names any subject; "
                      "without a role, a recommendation's one role-less candidate is recommended unless another "
                      "subject is, and any other subject about")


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
    from report import status, testing
    profile = research_profile(args)
    data = _regular_file(args.body, "JUDGMENT_BODY_UNREADABLE")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise refuse("JUDGMENT_BODY_UNREADABLE", f"{args.body} is not UTF-8", missing=(args.body,)) from exc
    added = judgments.add_judgment(profile, args.kind, args.line, args.based_on, text,
                                   [_subject(item) for item in args.subjects or ()], args.supersedes,
                                   args.variants, args.decision)
    if args.kind in ("recommendation", "priority"):
        with contextlib.suppress(Refusal), db.connect(profile, "reader") as conn:  # the judgment is written either way
            added["next_actions"] = status.line_gates(conn, lines.read_line(conn, args.line))[1]
    if args.kind == "recommendation":
        with contextlib.suppress(Refusal):
            added["tell_user"] = testing.recommendation_line(profile, added["judgment_id"], added["ledger_commit"])
    return added


COMMANDS = [
    command(candidate_publish, "candidate", "publish", "publish one single-file source as a candidate", (
        "one candidate row (revision = the strategy ID's highest + 1); the same strategy ID, source, entry class "
        "and parent again is a replay returning the stored record",
        "candidate, source_sha256, parent, ledger_commit, replayed"), LEDGER,
         option("--file", required=True,
                help="the UTF-8 strategy source file, a regular file whose bytes are not already a candidate; parsed "
                     "and compiled, never run; its header carries the 27 duty lines, each with a valid stance, and "
                     "it names PAPER_RECOVERY, on_save or on_load"),
         option("--strategy-id", required=True, help="strategy ID; a new one starts at revision 1"),
         option("--entry-class", required=True,
                help="the entry class name: exactly one top-level class of that name in the file"),
         option("--description", required=True, help="one line on what the candidate does"),
         option("--parent", help="parent candidate as ID@N (omit for a root); given with --difference"),
         option("--difference", help="what changed from the parent; given with --parent")),
    command(candidate_show, "candidate", "show", "a candidate record without its source", (
        "nothing",
        "candidate, strategy_id, revision, source_sha256 (recomputed from the source), entry_class, description, "
        "parent, difference, created_at, ledger_commit"), LEDGER, CANDIDATE, AT),
    command(candidate_export, "candidate", "export", "a candidate's source as a temporary working copy", (
        "the source file (--output, new, under the temporary root) and AGENTS.md and strategy-header.md beside "
        "it (from the packaged templates); no ledger write",
        "candidate, source_sha256, path, bytes, ledger_commit, notes (files written)"), LEDGER,
         CANDIDATE,
         option("--output", required=True,
                help="new source file under the temporary root, in a fresh candidate working directory; "
                     "AGENTS.md and strategy-header.md beside it must also be absent"),
         AT),
    command(_candidate_new, "candidate", "new", "a strategy scaffold in a new temporary directory", (
        "a new directory under the temporary root with strategy.py (an entry class stub with the packaged "
        "strategy header), AGENTS.md and strategy-header.md; no ledger, no database read",
        "output, files"),
         OUTPUT, option("--strategy-id", required=True, help="strategy ID for the file header"),
         option("--entry-class", default="Strategy1",
                help="entry class name, a free Python class name (default: Strategy1)")),
    command(candidate_list, "candidate", "list", "every candidate with its registration attempts", (
        "nothing",
        "ledger_commit, checker, candidates [{strategy_id, revision, source_sha256, entry_class, "
        "description, parent_source_sha256, parent, difference, created_at, attempts "
        "[{registration_id, trial_id, run_status, availability}], valid_evidence}]; large; a run whose records "
        "do not verify is listed as unavailable, not refused"), LEDGER, AT),
    command(evidence_add, "evidence", "add", "append an evidence bundle", (
        "one evidence bundle and its files (writer); --note stored as note.md; the same name and content again is "
        "a replay",
        "bundle, files {path: sha256}, write_status (written or replayed), ledger_commit"), LEDGER,
         option("--bundle", required=True,
                help="new bundle name, outside the product namespaces lifecycle-* and trial-N-*"),
         option("--file", action="append", default=[],
                help="a file to add (repeatable); a directory is walked; no links, no video, audio, subtitles or "
                     "complete transcript, no empty file, none over 64 MiB"),
         option("--note", help="text stored as note.md (a bundle needs files or a note)")),
    command(evidence_export, "evidence", "export", "a bundle's files into a new temporary directory", (
        "the bundle's files, each hash recomputed, into a new directory under the temporary root; no ledger write",
        "bundle, at_commit, path, files [{name, sha256, bytes}]"), LEDGER,
         option("--bundle", required=True, help="bundle name, product namespaces included"), OUTPUT, AT),
    command(judgment_add, "judgment", "add", "append one judgment", (
        "one judgment row and its subject rows; the same content again is a replay",
        "judgment_id, ledger_commit, replayed; next_actions after a recommendation or a priority (as `research state` answers them); "
        "tell_user after a recommendation: the line its message to the user carries (the trials behind it, both ends of "
        "the recommended run's deflated Sharpe, its development gate and the other lines whose windows overlap; null "
        "before the line's first research trial)"), LEDGER,
         option("--kind", required=True, help="recommendation, priority, interpretation or search_exposure"),
         option("--line", required=True, help="research line name (its slug)"),
         option("--based-on", required=True,
                help="the ledger commit the judgment reads: an ancestor of the head, not before the line"),
         option("--body", required=True, help="UTF-8 regular text file of at most 65,535 bytes, not blank"),
         option("--subject", action="append", dest="subjects", default=[],
                help=f"{SUBJECT_FORM} (repeatable; {SUBJECT_ROLES_HELP})"),
         option("--variants", type=int, help="search_exposure only, and required there: the rule or parameter "
                "variants assessed against the line's data without a replay (0 or more)"),
         option("--decision", choices=judgments.DECISIONS, help="priority only: the decision made for the user it "
                "records; required when the body's first line names one"),
         option("--supersedes", type=int,
                help="the judgment ID this one replaces: of the same kind and line, not already superseded"),
         epilog="A judgment binds to a line, its subjects and the --based-on commit and is never edited. --supersedes "
                "corrects the same conclusion; an independent conclusion is a new judgment, and both stay readable "
                "(`research state --history`)."),
]
