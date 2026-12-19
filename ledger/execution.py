"""Execution starts and captures (`ledger.start_bundle`, `ledger.seal_capture`, `ledger.read_capture`).

Before a replay's container starts, its trial row (with the execution identity the coverage receipt
gives), its instruments and its start bundle trial-<trial_id>-start land in one commit: every attempt has
an identity before it has output. The start bundle holds the coverage receipt, and the source bytes
only when no candidate holds them. The working directory gets a marker naming the trial and its start
operation (`WORKDIR_MARKER`); a capture is sealed only from the directory that holds it. When the replay
ends (completed, interrupted or a host failure), `seal_capture` writes the stages and outcome
(trial_capture), each file's status (trial_file: captured, captured empty, hashed, missing or not started)
and the captured bytes (trial-<trial_id>-capture). The source and the coverage receipt are only hashed
(their bytes are the candidate's or the start bundle's), and so are a sealed run's native reports and
semantic fingerprint (their bytes stay a working copy the ingest checks against; the run row keeps the
fingerprint). `read_capture` reads it back with every hash checked; `precheck_rows` gives the table row
counts a complete precheck capture fingerprints. A trial is sealed once. A capture keeps the head and tail
of an output log over `LOG_LIMIT` and the first `FINDINGS_KEPT` findings of its audit result, so a replay's
capture stays inside its limit (ceremony audit C2); a capture still over it is refused and writes nothing
itself (a research or history replay then stores an invalid run, `ledger.trials.ingest_capture_refusal`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import TypeGuard

from engine.compare import TABLES, WORKING
from engine.config import RUNTIME_CONTRACT
from ledger import db, evidence, problems
from shared.errors import Refusal
from shared.paths import read_regular
from shared.refusals import refuse


SOURCE = "strategy.py"
WORKDIR_MARKER = "trial.json"  # {trial_id, op_id} of the start write; outside every container mount
CAPTURED_SOURCE = "source/strategy.py"
TRIAL_COLUMNS = "trial_id, purpose, source_sha256, image_ref, platform, build_revision, runner_argv, op_id"
SYMBOLS = "--symbols"


def _symbols_at(argv: list) -> tuple[int, int] | None:
    """(start, end) of the values after the first --symbols flag, or None without one."""
    if SYMBOLS not in argv:
        return None
    start = argv.index(SYMBOLS) + 1
    return start, next((at for at in range(start, len(argv)) if argv[at].startswith("--")), len(argv))


def stored_argv(argv: list[str], instruments: list[str]) -> list[str] | None:
    """The runner argv as its trial row stores it: a --symbols list equal to the trial's instruments (trial_instrument,
    sorted) keeps only its flag, which runner_argv fills again; None for an argv runner_argv could not give back (a
    bare --symbols flag)."""
    found = _symbols_at(argv)
    if found is None:
        return list(argv)
    start, end = found
    if start == end:
        return None
    return [*argv[:start], *argv[end:]] if argv[start:end] == sorted(instruments) else list(argv)


def runner_argv(stored: list, instruments: list[str]) -> list:
    """The runner argv of a trial from its stored row (stored_argv) and its instruments."""
    found = _symbols_at(stored)
    if found is None or found[0] != found[1]:
        return list(stored)
    return [*stored[:found[0]], *sorted(instruments), *stored[found[0]:]]


def trial_instruments(conn: db.LedgerConnection, trial_ids: Iterable[int]) -> dict[int, list[str]]:
    """The instruments of each trial, sorted."""
    found: dict[int, list[str]] = {}
    for trial_id, symbol in conn.rows_in("SELECT trial_id, symbol FROM trial_instrument WHERE trial_id IN ()",
                                         list(trial_ids)):
        found.setdefault(trial_id, []).append(symbol)
    return {trial_id: sorted(symbols) for trial_id, symbols in found.items()}


def runtime_identity(trial: Mapping) -> dict:
    """The runtime identity a trial row records (the digest read from its image reference); its contract is the
    one this ledger's generation runs (a contract change starts a new ledger)."""
    identity = {"image_ref": trial["image_ref"], "image_digest": db.image_digest(trial["image_ref"]),
                "platform": trial["platform"], "runtime_contract": RUNTIME_CONTRACT}
    if trial.get("build_revision"):
        identity["build_revision"] = trial["build_revision"]
    return identity


def start_bundle(conn: db.LedgerConnection, trial_id: int, coverage: bytes, source: bytes) -> str:
    """Write trial-<trial_id>-start inside the caller's write: the coverage receipt, and the source bytes
    only when no candidate holds them (an exploration of an unpublished file)."""
    bundle = f"trial-{trial_id}-start"
    files = {problems.COVERAGE: coverage}
    if not conn.rows("SELECT 1 FROM candidate WHERE source_sha256 = %s", (hashlib.sha256(source).hexdigest(),)):
        files[SOURCE] = source
    evidence.write_files(conn, bundle, files, kind="start", trial_id=trial_id)
    return bundle


def write_marker(workdir: Path, trial_id: int, op_id: str) -> None:
    """Mark `workdir` as the working directory of trial `trial_id` (its start write `op_id`)."""
    (Path(workdir) / WORKDIR_MARKER).write_bytes(db.canonical_json({"trial_id": trial_id, "op_id": op_id}).encode())


def require_marker(workdir: Path, trial: Mapping) -> None:
    """Refuse EXECUTION_IDENTITY unless `workdir` holds the marker of this trial's start write."""
    marker = _json(read_regular(Path(workdir) / WORKDIR_MARKER))
    if marker != {"trial_id": trial["trial_id"], "op_id": trial["op_id"]}:
        raise refuse("EXECUTION_IDENTITY", f"{workdir} is not the working directory trial {trial['trial_id']} started "
                                           "in", missing=(WORKDIR_MARKER,))


def _json(data: bytes | None):
    try:
        return json.loads(data.decode("utf-8")) if data is not None else None
    except (UnicodeDecodeError, ValueError):
        return None


def _bundles(conn: db.LedgerConnection, names: Sequence[str],
             paths: Sequence[str] | None = None) -> dict[str, dict[str, bytes] | Refusal]:
    """Every file of each named bundle (only those at `paths` when given) with its hash recomputed (as
    ledger.load_bundle), by bundle, in one read per db.IN_BATCH names; a bundle that does not exist is absent, one holding
    a file that fails its hash maps to the refusal."""
    found: dict[str, dict[str, bytes] | Refusal] = {}
    only = "" if paths is None else f" AND e.path IN ({db.marks(paths)})"
    for bundle, in conn.rows_in("SELECT bundle FROM evidence_bundle WHERE bundle IN ()", names):
        found[bundle] = {}
    for bundle, path, content, stored in conn.rows_in(f"SELECT e.bundle, e.path, c.content, e.sha256 FROM "
                                                      f"{evidence.FILES_FROM} WHERE e.bundle IN (){only} "
                                                      "ORDER BY e.bundle, e.path", names, after=tuple(paths or ())):
        files = found.get(bundle)
        if not isinstance(files, dict):
            continue
        content = bytes(content)
        if hashlib.sha256(content).hexdigest() != stored:
            found[bundle] = refuse("LEDGER_CORRUPT", f"stored file {bundle}/{path} differs from its content hash",
                                   missing=(f"{bundle}/{path}",))
            continue
        files[path] = content
    return found


def _files(bundles: Mapping[str, dict[str, bytes] | Refusal], bundle: str) -> dict[str, bytes] | None:
    found = bundles.get(bundle)
    if isinstance(found, Refusal):
        raise found
    return None if found is None else dict(found)


@db.pinned_read
def read_capture(conn: db.LedgerConnection, trial_id: int) -> dict:
    """The original execution capture of a trial, every file hash checked.

    Always: `start` (the trial's start facts: purpose, runtime_identity, argv and the coverage receipt's
    input_identity), `input_coverage` (the parsed receipt, None when it is not JSON) and
    `input_coverage_bytes`. Without a capture: {status: missing, reason}.
    With one: {status: captured, purpose, stages, outcome, argv, files (captured bytes by path), statuses
    (status by path), listed (each file: status, sha256, length), runtime_failures, table_hashes}. A hashed
    file's bytes are elsewhere (`listed_sha256` gives the hash its readers check them against). Whether the
    capture makes the run unusable is not decided here.
    """
    found = read_captures(conn, (trial_id,))[trial_id]
    if isinstance(found, Refusal):
        raise found
    return found


# The captured files an availability reading and the derived measures read (the runtime failures and the audit
# result's native economics); with the start receipt, the only bytes a listing reads.
LISTING_FILES = (problems.RUNTIME_ERRORS, problems.AUDIT_RESULT)


def read_captures(conn: db.LedgerConnection, trial_ids: Iterable[int], *,
                  listing: bool = False) -> dict[int, dict | Refusal]:
    """read_capture of each trial, by trial ID, in one read of the rows and of the bundles per db.IN_BATCH trials; a
    trial read_capture refuses maps to its refusal. A `listing` read reads the bytes of the start receipt and
    LISTING_FILES only: every other captured file is listed by its stored hash (no length) and absent from
    `files`."""
    ids = sorted(set(trial_ids))
    stored: dict[str, dict[str, str]] | None = None
    trials: dict[int, dict] = {}
    captures: dict[int, dict] = {}
    listed: dict[int, dict[str, dict]] = {}
    for row in conn.rows_in(f"SELECT {TRIAL_COLUMNS} FROM trial WHERE trial_id IN ()", ids, dicts=True):
        trials[row["trial_id"]] = row
    for trial_id, symbols in trial_instruments(conn, ids).items():
        trials[trial_id]["instruments"] = symbols
    for row in conn.rows_in("SELECT * FROM trial_capture WHERE trial_id IN ()", ids, dicts=True):
        captures[row["trial_id"]] = row
    for row in conn.rows_in("SELECT * FROM trial_file WHERE trial_id IN () ORDER BY trial_id, path", ids, dicts=True):
        listed.setdefault(row["trial_id"], {})[row["path"]] = row
    names = [f"trial-{trial_id}-{part}" for trial_id in ids for part in ("start", "capture")]
    read = (problems.COVERAGE, *LISTING_FILES)
    bundles = _bundles(conn, names, read if listing else None)
    if listing:
        stored = {}  # the files a listing does not read; one it reads is stored only with its bytes
        for bundle, path, sha256 in conn.rows_in(f"SELECT bundle, path, sha256 FROM evidence WHERE bundle IN () "
                                                 f"AND path NOT IN ({db.marks(read)})", names, after=read):
            stored.setdefault(bundle, {})[path] = sha256
    found: dict[int, dict | Refusal] = {}
    for trial_id in ids:
        try:
            found[trial_id] = _capture(trial_id, trials.get(trial_id), captures.get(trial_id),
                                       listed.get(trial_id, {}), bundles, stored)
        except Refusal as exc:
            found[trial_id] = exc
    return found


def _stages_of(row: Mapping) -> dict:
    return {name: None if row[f"{name}_state"] is None else {"state": row[f"{name}_state"],
                                                             "exit_code": row[f"{name}_exit_code"]}
            for name in STAGES}


def _capture(trial_id: int, trial: dict | None, row: dict | None, rows: Mapping[str, dict],
             bundles: Mapping[str, dict[str, bytes] | Refusal], stored: Mapping[str, dict[str, str]] | None) -> dict:
    if trial is None:
        raise refuse("TRIAL_NOT_FOUND", f"no trial {trial_id} on this ledger version", missing=(str(trial_id),))
    start_files = _files(bundles, f"trial-{trial_id}-start")
    if start_files is None or problems.COVERAGE not in start_files:
        raise refuse("EXECUTION_IDENTITY", f"the start bundle of trial {trial_id} is missing",
                     missing=(f"trial-{trial_id}-start/{problems.COVERAGE}",))
    coverage_bytes = start_files[problems.COVERAGE]
    coverage = _json(coverage_bytes)
    argv = runner_argv(db.json_column(trial["runner_argv"]), trial.get("instruments", []))
    start = {"purpose": trial["purpose"], "runtime_identity": runtime_identity(trial), "argv": argv,
             "input_identity": coverage.get("input_identity") if isinstance(coverage, dict) else None}
    common = {"start": start, "input_coverage": coverage, "input_coverage_bytes": coverage_bytes}
    if row is None:
        return {"status": "missing", **common,
                "reason": "the original final capture is missing; later probes cannot replace it"}
    bundle = f"trial-{trial_id}-capture"
    files = _files(bundles, bundle) or {}
    hashes = {} if stored is None else stored.get(bundle, {})  # a listing read's files without their bytes
    if (set(files) | set(hashes)) - {path for path, entry in rows.items() if entry["status"] == "captured"}:
        raise refuse("LEDGER_CORRUPT", f"the capture of trial {trial_id} holds files it does not list as captured",
                     missing=(bundle,))
    captured, statuses, listed = {}, {}, {}
    for path, entry in sorted(rows.items()):
        status = entry["status"]
        if status == "captured":
            if path in files:
                captured[path] = files[path]
                listed[path] = {"status": status, "sha256": hashlib.sha256(files[path]).hexdigest(),
                                "length": len(files[path])}
            elif path in hashes:
                listed[path] = {"status": status, "sha256": hashes[path]}
            else:
                raise refuse("LEDGER_CORRUPT", f"{bundle}/{path} is listed captured but not stored",
                             missing=(f"{bundle}/{path}",))
        elif status == "hashed":
            listed[path] = {"status": status, "sha256": entry["sha256"], "length": entry["length"]}
        else:
            listed[path] = {"status": status}
        statuses[path] = status
    source = listed.get(CAPTURED_SOURCE)
    if source is not None and source["status"] != "missing" and (
            source["status"] != "hashed" or source["sha256"] != trial["source_sha256"]):
        raise refuse("EXECUTION_IDENTITY", f"the sealed source of trial {trial_id} is stored or is not the trial's "
                                           "source", missing=(f"{bundle}/{CAPTURED_SOURCE}",))
    failures = []
    for line in captured.get(problems.RUNTIME_ERRORS, b"").decode("utf-8", errors="replace").splitlines():
        if line.strip():
            parsed = _json(line.encode("utf-8"))
            failures.append(parsed if parsed is not None else {"unparsed": line})
    tables = row["table_hashes"]
    return {"status": "captured", "purpose": trial["purpose"], "stages": _stages_of(row),
            "outcome": {"kind": row["outcome_kind"], "detail": row["outcome_detail"]}, "argv": argv,
            "files": captured, "statuses": statuses, "listed": listed, "runtime_failures": failures,
            "table_hashes": db.json_column(tables), **common}


def precheck_rows(conn: db.LedgerConnection, trial_id: int) -> dict[str, int] | None:
    """{table: rows} the complete sealed capture of a precheck fingerprints (`ledger.sealed_rows`); None
    when the capture is missing, malformed, incomplete or not a precheck's."""
    try:
        capture = read_capture(conn, trial_id)
    except Refusal as exc:
        if exc.code == "EXECUTION_IDENTITY":
            return None
        raise
    return problems.sealed_rows(capture) if capture.get("purpose") == "precheck" else None


def listed_sha256(capture: Mapping, path: str) -> str | None:
    """The SHA-256 a read capture records for one file it hashed, else None."""
    entry = (capture.get("listed") or {}).get(path)
    if isinstance(entry, Mapping) and entry.get("status") == "hashed":
        return entry.get("sha256")
    return None


def read_files(workdir: Path, paths) -> dict[str, bytes]:
    """The regular files of `paths` under `workdir` (never through a link); a missing one is left out.
    A reader checks them against the capture's hashes (problems.sealed)."""
    return {path: data for path in paths if (data := read_regular(Path(workdir) / path)) is not None}


# Sealing (seal_capture)

PROCESS = "process.json"  # the replay entry's record of stages and commands; checked, not stored
NATIVE_LOG = "native.stdout.txt"  # a clean capture records only its hash: a replay gives it back
CAPTURE_FILES = (NATIVE_LOG, "native.stderr.txt", "audit.stdout.txt", "audit.stderr.txt",
                 "fingerprint.stdout.txt", "fingerprint.stderr.txt", problems.RUNTIME_ERRORS, problems.SUMMARY,
                 problems.AUDIT_RESULT, problems.FINGERPRINT_RESULT)
# Stored once elsewhere, so every capture records only their hash and length: the source (the candidate,
# or the start receipt of an unpublished exploration) and the coverage receipt (the start receipt).
HASHED_INPUTS = (CAPTURED_SOURCE, problems.COVERAGE)
AUDIT_FILES = frozenset({"audit.stdout.txt", "audit.stderr.txt", problems.AUDIT_RESULT})
FINGERPRINT_FILES = frozenset({"fingerprint.stdout.txt", "fingerprint.stderr.txt", problems.FINGERPRINT_RESULT})
STAGE_FILES = {"audit": AUDIT_FILES, "fingerprint": FINGERPRINT_FILES}
STAGES = ("native", "audit", "fingerprint")
# Formal reports and reports of a clean, reproducible precheck stay a working copy. A precheck's
# fingerprint is kept in its capture (it has no run row); formal fingerprints live in the run row.
REPORT_OUTPUTS = tuple(f"reports/{file}" for file, _ in TABLES.values())
HASHED_OUTPUTS = (*REPORT_OUTPUTS, problems.FINGERPRINT_RESULT)
# The reports engine.audit_main needs before the auditor runs (engine.write_native_reports writes them).
NATIVE_REPORTS = ("summary.json", "orders.csv", "fills.csv", "positions.csv", "account.csv", "returns_series.csv",
                  "order_events.jsonl.gz")
OUTCOMES = ("completed", "interrupted", "host_failure")
STATES = ("started", "exited")
CAPTURE_LIMIT = 32 * 1024 * 1024  # bytes of one capture; an uncalibrated example value
PRECHECK_CAPTURE_LIMIT = 512 * 1024 * 1024  # failed/nonreproducible prechecks retain originals; unchanged limit
LOGS = frozenset(name for name in CAPTURE_FILES if name.endswith((".stdout.txt", ".stderr.txt")))
LOG_LIMIT = 1024 * 1024  # bytes of one stored output log, head and tail; an uncalibrated example value
FINDINGS_KEPT = 1000  # findings an audit result keeps, its first; an uncalibrated example value


def _stage_valid(value, required: bool) -> bool:
    if value is None:
        return not required
    if not isinstance(value, Mapping):
        return False
    if value.get("state") not in STATES:
        return False
    code = value.get("exit_code")
    if value["state"] == "started":
        return code is None
    return isinstance(code, int) and not isinstance(code, bool)


def _stages_valid(stages: object) -> TypeGuard[Mapping]:
    return (isinstance(stages, Mapping) and not set(stages) - set(STAGES)
            and _stage_valid(stages.get("native"), True) and _stage_valid(stages.get("audit"), False)
            and _stage_valid(stages.get("fingerprint"), False))


def _stage_facts(stages: Mapping) -> dict:
    return {name: None if stages.get(name) is None else {"state": stages[name]["state"],
                                                         "exit_code": stages[name]["exit_code"]}
            for name in STAGES}


def _ran(stage) -> bool:
    return isinstance(stage, Mapping) and stage.get("state") in STATES


def stage_ok(stage) -> bool:
    """Whether a capture stage ran and exited 0."""
    return isinstance(stage, Mapping) and stage.get("state") == "exited" and stage.get("exit_code") == 0


def completed_cleanly(capture: Mapping) -> bool:
    """Whether a read_capture result is captured, its native and audit stages exited 0, its outcome completed and it
    holds no runtime failure."""
    stages, outcome = capture.get("stages"), capture.get("outcome")
    stages = stages if isinstance(stages, Mapping) else {}
    return (capture.get("status") == "captured" and stage_ok(stages.get("native")) and stage_ok(stages.get("audit"))
            and isinstance(outcome, Mapping) and outcome.get("kind") == "completed"
            and not capture.get("runtime_failures"))


def _bounded(name: str, data: bytes) -> bytes:
    """The bytes a capture stores of a file: an output log over LOG_LIMIT keeps its head and tail around a line naming
    what was left out, LOG_LIMIT bytes in all; an audit result with more than FINDINGS_KEPT findings keeps the first
    of them and `findings_total` (and `truncated_from`, the original's length and hash). Every other file, and one
    within its bound, is stored as it is; bounded bytes are within their bound, so bounding them again keeps them."""
    original = f"{len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()}"
    if name in LOGS and len(data) > LOG_LIMIT:
        half = max(0, (LOG_LIMIT - len(f"\n[... {len(data)} bytes left out of {original} ...]\n")) // 2)
        left = len(data) - 2 * half
        return data[:half] + f"\n[... {left} bytes left out of {original} ...]\n".encode() + data[len(data) - half:]
    if name == problems.AUDIT_RESULT:
        audit = _json(data)
        if isinstance(audit, dict) and isinstance(audit.get("findings"), list) and len(audit["findings"]) > FINDINGS_KEPT:
            kept = {**audit, "findings": audit["findings"][:FINDINGS_KEPT], "findings_total": len(audit["findings"]),
                    "truncated_from": original}
            return (json.dumps(kept, indent=2) + "\n").encode("utf-8")
    return data


def _capture_files(workdir: Path, purpose: str, facts: Mapping,
                   outcome: Mapping | None = None) -> tuple[dict, dict[str, bytes], dict[str, bytes]]:
    """(manifest entries, stored bytes, the bounded ones among them) of what exists in the working directory, by
    the capture rule.

    A clean capture (every stage exited 0, the outcome completed) hashes the native log, which a replay gives back;
    a failed or interrupted one keeps it. A clean precheck with a completed fingerprint also hashes its regenerable
    native tables, retaining its summary, audit and fingerprint once. Failed, interrupted or nonreproducible prechecks
    keep their original reports. This storage choice does not change precheck admission requirements.
    """
    names = list(CAPTURE_FILES)
    audit = _json(read_regular(workdir / problems.AUDIT_RESULT) or b"")
    clean = (outcome or {}).get("kind") == "completed" and all(stage_ok(facts.get(stage)) for stage in STAGES)
    cacheable = (purpose == "precheck" and clean
                 and isinstance(_json(read_regular(workdir / problems.FINGERPRINT_RESULT) or b""), dict)
                 and isinstance(audit, dict) and audit.get("passed") is True
                 and not (read_regular(workdir / problems.RUNTIME_ERRORS) or b"").strip())
    hashed = HASHED_INPUTS + ((NATIVE_LOG,) if clean else ()) + (REPORT_OUTPUTS if cacheable
                                                                 else () if purpose == "precheck" else HASHED_OUTPUTS)
    reports = workdir / "reports"
    if purpose == "precheck" and reports.is_dir() and not reports.is_symlink():
        for path in sorted(reports.rglob("*")):
            name = path.relative_to(workdir).as_posix()
            if name not in names and not path.is_dir() and path.name != WORKING:  # a killed replay's working copy
                names.append(name)
    not_started = {name for stage, files in STAGE_FILES.items() if not _ran(facts.get(stage)) for name in files}
    listed: dict[str, dict[str, str | int]] = {}
    stored: dict[str, bytes] = {}
    cut: dict[str, bytes] = {}
    for name in dict.fromkeys([*names, *hashed]):
        if name in not_started:
            listed[name] = {"status": "not_started"}
            continue
        data = read_regular(workdir / name)
        if data is not None and name not in hashed and (bounded := _bounded(name, data)) != data:
            cut[name] = data = bounded
        if data is None:
            listed[name] = {"status": "missing"}
        elif name in hashed:
            listed[name] = {"status": "hashed", "sha256": hashlib.sha256(data).hexdigest(), "length": len(data)}
        elif not data:
            listed[name] = {"status": "captured_empty"}
        else:
            listed[name] = {"status": "captured", "sha256": hashlib.sha256(data).hexdigest(), "length": len(data)}
            stored[name] = data
    return listed, stored, cut


def _keep_bounded(workdir: Path, cut: Mapping[str, bytes]) -> None:
    """Put each bounded file (`_bounded`) in the working directory in place of its file, so ingest and a kept-directory
    read verify it against the capture; a copy of the original replaces `<name>.full` beside it, which no capture
    lists. Each is written to a fresh temporary file first, removed if the write fails."""
    for name, data in cut.items():
        path = workdir / name
        for target, content in ((path.with_name(f"{path.name}.full"), path.read_bytes()), (path, data)):
            descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
            try:
                with os.fdopen(descriptor, "wb") as file:
                    file.write(content)
                os.replace(temporary, target)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise


def _check_size(stored: dict[str, bytes], purpose: str, trial_id: int) -> None:
    limit = PRECHECK_CAPTURE_LIMIT if purpose == "precheck" else CAPTURE_LIMIT
    total = sum(len(data) for data in stored.values())
    largest = max((len(data) for data in stored.values()), default=0)
    if total > limit or largest > evidence.MAX_FILE_BYTES:
        raise refuse("EXECUTION_CAPTURE_LIMIT", f"the capture of trial {trial_id} holds {total} bytes (largest file "
                                                f"{largest}); the {purpose} limit is {limit} bytes and "
                                                f"{evidence.MAX_FILE_BYTES} per file", missing=(f"trial-{trial_id}",),
                     expected=f"at most {limit} bytes")


def _start_of(conn: db.LedgerConnection, trial_id: int) -> tuple[dict, bytes]:
    """(trial row, coverage receipt bytes of its start bundle)."""
    trial = conn.one(f"SELECT {TRIAL_COLUMNS} FROM trial WHERE trial_id = %s", (trial_id,))
    files = _files(_bundles(conn, (f"trial-{trial_id}-start",)), f"trial-{trial_id}-start") if trial else None
    if trial is None or files is None or problems.COVERAGE not in files:
        raise refuse("EXECUTION_START_MISSING", f"trial {trial_id} has no trial row or no start bundle",
                     missing=(f"trial-{trial_id}-start",))
    trial["runner_argv"] = runner_argv(db.json_column(trial["runner_argv"]),
                                       trial_instruments(conn, (trial_id,)).get(trial_id, []))
    return trial, files[problems.COVERAGE]


def recorded_coverage(conn: db.LedgerConnection, trial_id: int) -> dict:
    """A trial's coverage receipt from its start bundle, parsed (EXECUTION_START_MISSING without one)."""
    found = _json(_start_of(conn, trial_id)[1])
    if not isinstance(found, dict):
        raise refuse("EXECUTION_IDENTITY", f"the coverage receipt of trial {trial_id} is not a JSON object",
                     missing=(f"trial-{trial_id}-start/{problems.COVERAGE}",))
    return found


def recorded_inputs(coverage: Mapping) -> dict:
    """The market inputs a run's coverage receipt records, as registration.inputs.market_inputs takes them:
    `selection` (its input identity's, {"universe": true} or {"symbols": [...]}), `include_quotes` (the quote
    environment), `include_trades` and `include_metrics` (an export receipt counts trades, --trade-ticks, or
    metrics, --metrics)."""
    identity = coverage.get("input_identity")
    if not isinstance(identity, Mapping) or not isinstance(identity.get("selection"), Mapping):
        raise refuse("EXECUTION_IDENTITY", "the coverage receipt records no input selection",
                     missing=("input_identity.selection",))
    pieces = [piece for receipt in (coverage.get("export_receipts") or {}).values() for piece in receipt.get("pieces", [])]
    account = (coverage.get("effective_config") or {}).get("account") or {}
    return {"selection": dict(identity["selection"]), "include_quotes": account.get("execution") == "quotes",
            "include_trades": any("trade" in piece.get("counts", {}) for piece in pieces),
            "include_metrics": any("metrics" in piece.get("counts", {}) for piece in pieces)}


def _require_process(workdir: Path, trial_id: int, argv: list, facts: Mapping) -> None:
    """The stages are the ones the entry's process record holds, its runner command the trial's argv: the product
    wrote both, so a difference is a defect, asserted (ceremony audit C4)."""
    process = _json(read_regular(workdir / PROCESS) or b"")
    commands = process.get("commands") if isinstance(process, dict) else None
    recorded = process.get("stages") if isinstance(process, dict) else None
    argv = argv if isinstance(argv, list) else []
    ran = {name for name, stage in facts.items() if _ran(stage)}
    assert (isinstance(recorded, Mapping) and _stages_valid(recorded) and _stage_facts(recorded) == dict(facts)
            and process.get("trial_id") == trial_id and isinstance(commands, Mapping) and set(commands) == ran
            and all(isinstance(command, list) and all(isinstance(item, str) for item in command)
                    for command in commands.values())
            and argv and list(commands.get("native", []))[-len(argv):] == argv), \
        f"the stages or commands of trial {trial_id} differ from the process record {workdir / PROCESS}"


def _require_coverage(workdir: Path, trial_id: int, coverage: bytes) -> None:
    if read_regular(workdir / problems.COVERAGE) != coverage:
        raise refuse("COVERAGE_MISMATCH", f"the coverage receipt of trial {trial_id} in {workdir} is not the one its "
                                          "start bundle holds", missing=(problems.COVERAGE,))


def _table_hashes(workdir: Path) -> dict | None:
    """The semantic fingerprint in the working directory, in run.fingerprints' shape; None without one."""
    return problems.json_object(read_regular(workdir / problems.FINGERPRINT_RESULT))


def _capture_rows(trial_id: int, listed: Mapping[str, Mapping]) -> list[tuple]:
    """trial_file rows: a hashed file keeps its hash and length; a captured file's are its stored bytes'."""
    return [(trial_id, path, entry["status"], entry.get("sha256") if entry["status"] == "hashed" else None,
             entry.get("length") if entry["status"] == "hashed" else None) for path, entry in sorted(listed.items())]


def seal_capture(conn: db.LedgerConnection, trial_id: int, workdir: Path, stages: Mapping, outcome: Mapping, *,
                 table_hashes: bool = False) -> dict:
    """Seal the stages, outcome and files the working directory holds, in one write. A bounded log or audit result
    (`_bounded`) replaces its file in the working directory once the size is checked (`_keep_bounded`);
    a trial that already has a run (its capture was refused for size) is refused.

    `stages` {native: {state, exit_code}, audit and fingerprint: same or None (did not run)}, as the
    process record holds them;
    `outcome` {kind: completed | interrupted | host_failure, detail}. The same capture again is an
    idempotent replay; any other capture is refused. `table_hashes`
    (a reproduction on another image) keeps the semantic fingerprint itself, in run.fingerprints' shape:
    the capture otherwise holds only the fingerprint file's hash, which cannot agree across images.
    """
    trial, coverage = _start_of(conn, trial_id)
    # The stages and outcome are the replay entry's own (its process record): asserted, not refused (C4).
    assert _stages_valid(stages) and isinstance(outcome, Mapping) and outcome.get("kind") in OUTCOMES, \
        "the stages or outcome of the capture are malformed"
    bundle = f"trial-{trial_id}-capture"
    if conn.rows("SELECT 1 FROM run WHERE trial_id = %s", (trial_id,)):  # a capture refused for size is spent as a run
        raise refuse("RUN_ALREADY_INGESTED", f"trial {trial_id} already has a run; its capture stays missing",
                     missing=(str(trial_id),))
    workdir = Path(workdir)
    require_marker(workdir, trial)
    facts = _stage_facts(stages)
    _require_process(workdir, trial_id, trial["runner_argv"], facts)
    _require_coverage(workdir, trial_id, coverage)
    listed, stored, cut = _capture_files(workdir, trial["purpose"], facts, outcome)
    _check_size(stored, trial["purpose"], trial_id)
    _keep_bounded(workdir, cut)
    detail = outcome.get("detail")
    hashes = _table_hashes(workdir) if table_hashes else None
    head = (trial_id, *(value for name in STAGES for value in (
        (facts[name] or {}).get("state"), (facts[name] or {}).get("exit_code"))),
        outcome["kind"], None if detail is None else str(detail),
        db.canonical_json(hashes) if hashes is not None else None)
    rows = _capture_rows(trial_id, listed)
    digests = evidence.digests(stored)

    def insert(c, op):
        c.rows("INSERT INTO trial_capture (trial_id, native_state, native_exit_code, audit_state, audit_exit_code, "
               "fingerprint_state, fingerprint_exit_code, outcome_kind, outcome_detail, table_hashes) "
               "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", head)
        c.many("INSERT INTO trial_file (trial_id, path, status, sha256, length) VALUES (%s, %s, %s, %s, %s)", rows)
        if stored:
            evidence.write_files(c, bundle, stored, kind="capture", trial_id=trial_id)
        return {"bundle": bundle}

    def replay(c, row):
        hashes_stored = row["table_hashes"]
        stored_head = (row["trial_id"], *(row[f"{name}_{part}"] for name in STAGES for part in ("state", "exit_code")),
                       row["outcome_kind"], row["outcome_detail"],
                       None if hashes_stored is None else db.canonical_json(db.json_column(hashes_stored)))
        same = (stored_head == head and c.rows("SELECT trial_id, path, status, sha256, length FROM trial_file WHERE trial_id = %s ORDER BY "
                       "path", (trial_id,)) == [tuple(item) for item in rows]
                and (evidence.bundle_digests(c, bundle) or {}) == digests)
        if not same:
            raise refuse("BUNDLE_EXISTS", f"trial {trial_id} already has another execution capture", missing=(bundle,))
        return {"bundle": bundle}

    written = db.write(conn, "seal_capture", {"trial_id": trial_id, "files": rows, "stored": digests},
                       "trial_capture", insert, replay, op_id=str(trial_id), key="trial_id",
                       attempts=db.WRITE_ATTEMPTS)
    return {"bundle": bundle, "status": "captured", "files": {path: digests[path] for path in stored},
            "ledger_commit": written["commit"], "replayed": written["replayed"]}
