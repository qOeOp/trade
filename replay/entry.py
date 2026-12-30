"""The one replay entry (`replay.explore`, `replay.precheck`, `replay.run`, `replay.seal`, `replay.stage_trial`,
`replay.execute`, `replay.replay_unrecorded`, `replay.input_coverage`, `replay.audit_problems`).

Every replay goes the same way: resolve the pinned runtime image, export the market inputs of one
market day and compute their identity, probe the image for its effective configuration, write the
coverage receipt, then write the trial, its binding and its start receipt in one transaction; only
after that commit does the runner start, followed by the independent auditor and the semantic
fingerprint in the same image (each its own named container), and the execution capture is sealed
whatever the outcome. A sealed replay starts once the replays running on the host leave room for it in the
Docker engine's memory (`admitted`, replay.room; it reserves by its size, `reserved`), waiting for it before its
probe, which reads the export inside that room (#6254), and before its trial is written. Explorations and prechecks take only a CI image of this repository, from any
branch (runtime.require_ci_build, checked after the probe), and keep their reports in a new temporary
directory; a research run binds the image of its cited precheck. Research and history replays are stored as runs,
invalid whenever the runner's output cannot be read, and their working directory deleted unless given as `output`, which keeps it as a cache of the
run's native reports (kept, and printed, when anything fails after its trial was written).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
import contextlib
from dataclasses import dataclass, replace
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from ledger import db, execution, lines, metrics, problems, server, strategies, trials
from ledger.coverage import FORMAT as COVERAGE_FORMAT
from shared import clock, files, paths
from shared.errors import Refusal
from shared.refusals import refuse
from registration import inputs as registration_inputs, precheck as source_precheck, register
from registration import runner as registration_runner, seams as registration_seams
from replay import room, seams
from runtime import container, pairing
from runtime.identity import IDENTITY_FIELDS, LAYOUT


COVERAGE = problems.COVERAGE
REPORTS, AUDIT, SOURCE, FINGERPRINT = "reports", "audit", "source", "fingerprint"
STRATEGY_DIR, NATIVE_MOUNT = "/strategy", "/native/reports"
COVERAGE_MOUNT = "/inputs/" + COVERAGE
AUDIT_COVERAGE_MOUNT = "/native/" + COVERAGE  # the auditor reads the receipt beside the reports (engine.audit_main)
INSPECTION = "runtime-inspection.json"
EXECUTION_BINDING = "execution.json"  # in source/, mounted read-only at STRATEGY_DIR
# Sealed replays work in a new directory here. None: the temporary directory (TMPDIR, else /tmp), where market
# exports are cached too; Docker must be able to mount both from the host.
WORK_ROOT: str | None = None
PRECHECK_SCOPE = "engineering evidence only; interface, causality, activity and readiness are an independent Agent's review"
# A stage log keeps its first LOG_HEAD and last LOG_TAIL bytes (whole lines): the engine logs every swallowed
# callback exception again, and runtime_failures.jsonl already counts each one. Uncalibrated example values.
LOG_HEAD, LOG_TAIL = 768 * 1024, 256 * 1024
PROGRESS_LINE = 4096


# Small helpers

class StageLog:
    """A stage log written as the container prints it that keeps its first LOG_HEAD and last LOG_TAIL bytes
    (whole lines) and, when it left anything out, one line in between that says how many bytes and lines;
    a log of at most LOG_HEAD + LOG_TAIL bytes and room for the note is kept whole. Nothing beyond those
    bytes ever reaches the disk. With a `relay` name, each whole line the engine writes as progress (engine.run,
    `{"progress": ...}`) is printed on this process's stderr after that name, as `replay run`'s progress."""

    def __init__(self, path: Path, relay: str | None = None):
        self.stream = path.open("wb")
        self.relay, self.line = relay, bytearray()  # the line written so far, while it may still be progress
        self.head = 0  # bytes written to the file, at most LOG_HEAD
        self.head_lines = 0  # of them, the bytes up to the last newline
        self.tail = bytearray()
        self.dropped = self.dropped_lines = 0

    def write(self, data: bytes) -> None:
        if self.relay is not None:
            self._relay(data)
        part = data[:LOG_HEAD - self.head]
        if part:
            self.stream.write(part)
            if b"\n" in part:
                self.head_lines = self.head + part.rfind(b"\n") + 1
            self.head += len(part)
        self.tail += data[len(part):]
        extra = len(self.tail) - LOG_TAIL - 256
        if extra > 0:
            self.dropped += extra
            self.dropped_lines += self.tail.count(b"\n", 0, extra)
            del self.tail[:extra]

    def _relay(self, data: bytes) -> None:
        *whole, self.line[:] = bytes(self.line + data).split(b"\n")
        for line in whole:
            if line.startswith(b'{"progress"'):
                print(f"{self.relay}: {line.decode(errors='replace')}", file=sys.stderr, flush=True)
        if len(self.line) > PROGRESS_LINE:  # no progress line is this long
            self.line[:] = b"-"

    def close(self) -> None:
        tail = bytes(self.tail)
        if self.dropped:
            kept = tail[len(tail) - LOG_TAIL:]
            kept = kept[kept.find(b"\n") + 1:]
            left = self.head - self.head_lines + self.dropped + len(tail) - len(kept)
            lines = self.dropped_lines + tail.count(b"\n", 0, len(tail) - len(kept))
            self.stream.truncate(self.head_lines)
            self.stream.seek(self.head_lines)
            tail = f"[replay entry: {left} bytes in {lines} lines left out of this log]\n".encode() + kept
        self.stream.write(tail)
        self.stream.close()


def _write_json(path: Path, value) -> None:
    """Write whole or not at all: a process killed while writing leaves the previous file (replay.watchdog reads
    the process record after a kill)."""
    encoded = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n").encode("utf-8")
    files.atomic_write(path, encoded)


def _read_json(path: Path):
    try:  # strict UTF-8, no BOM: a UnicodeDecodeError is a ValueError
        return None if (raw := paths.read_regular(path)) is None else json.loads(raw.decode("utf-8"))
    except ValueError:
        return None


def _identity4(identity: Mapping) -> dict:
    return {key: identity[key] for key in IDENTITY_FIELDS}


def _built(identity: Mapping) -> dict:
    """The runtime identity with the image's build revision when it has one: a trial records it (#4959)."""
    return {**_identity4(identity), **({"build_revision": identity["build_revision"]}
                                       if identity.get("build_revision") else {})}


def _export(market, at: str | None, runner_argv: list[str], fresh: bool, research,
            membership_end: int | None = None, terms_day: str | None = None,
            settlements: Mapping[str, tuple[int, str]] | None = None,
            notices: Mapping[str, int] | None = None) -> tuple[dict, dict]:
    """(runner inputs {window, selection, lifecycle_bundle}, exported inputs) of one replay."""
    runner = registration_runner.runner_inputs(list(runner_argv))
    return runner, registration_inputs.market_inputs(market, at, runner["window"], runner["selection"],
                                                     runner.get("lifecycle_bundle"), fresh, research,
                                                     membership_end=membership_end, terms_day=terms_day, settlements=settlements, notices=notices,
                                                     tracks=runner["tracks"])


def _prepare(workdir: Path, source: bytes, entry_class: str, source_sha256: str, identity: Mapping,
             inspection: Mapping, inputs: Mapping, runner_argv: list[str]) -> tuple[bytes, list[str], list]:
    """Create source/, reports/, audit/ and fingerprint/ with the source bytes, the execution binding, the
    inspection and the coverage receipt; returns (coverage receipt bytes, runner argv, runner mounts)."""
    workdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in (SOURCE, REPORTS, AUDIT, FINGERPRINT):
        (workdir / name).mkdir(mode=0o700, exist_ok=True)
    (workdir / SOURCE / "strategy.py").write_bytes(source)
    _write_json(workdir / INSPECTION, inspection)
    coverage = input_coverage(workdir, inputs, inspection).read_bytes()
    argv, mounts = registration_runner.container_runner_args(list(runner_argv), inputs)
    argv += _strategy_argv(workdir, identity, inspection, entry_class, source_sha256)
    return coverage, argv, [*mounts, (workdir / COVERAGE, COVERAGE_MOUNT, True),
                            (workdir / SOURCE, STRATEGY_DIR, True), (workdir / REPORTS, container.REPORTS, False)]


def _strategy_argv(workdir: Path, identity: Mapping, inspection: Mapping, entry_class: str,
                   source_sha256: str) -> list[str]:
    """The runner's strategy, execution binding and output options, the same for every replay: write
    source/execution.json (the runtime identity and the effective configuration the probe reported),
    which the runner checks against the configuration it resolves itself (EXECUTION_BINDING_MISMATCH),
    so a precheck loads exactly as a sealed replay does."""
    _write_json(workdir / SOURCE / EXECUTION_BINDING, {
        "runtime_identity": _identity4(identity), "effective_config": inspection.get("effective_config"),
        "effective_config_sha256": inspection.get("effective_config_sha256")})
    return ["--strategy-file", f"{STRATEGY_DIR}/strategy.py", "--strategy-class", entry_class,
            "--strategy-sha256", source_sha256, "--execution-binding", f"{STRATEGY_DIR}/{EXECUTION_BINDING}",
            "--output", container.REPORTS]


def _write[T](ledger: db.LedgerProfile, write: Callable[[db.LedgerConnection], T], patience: float | None = None) -> T:
    """db.write_once_back, whose wait the command's stop ends on any thread (a history test's segments run on several)."""
    return db.write_once_back(ledger, write, patience, seams.pause)


def _require_klines(identity: Mapping, source: bytes, entry_class: str, inputs: Mapping, window: Mapping) -> None:
    """KLINE_INTERVAL_NOT_HELD while the market has not imported a month of klines the source declares, from its history at the
    trading start on. The runner refuses only an interval the export holds nowhere, and would trade without those months'."""
    from engine import warmup
    if not (unimported := inputs.get("klines_unimported")):
        return
    for period, count in registration_seams.current.declared_warmup(dict(identity), source, entry_class).items():
        months = unimported.get(warmup.INTERVALS.get(period), [])
        if not months:
            continue
        first = warmup.history_range(window["trade_start"], period, count)[0] // 1_000_000
        if missing := [month.isoformat()[:7] for month in months if clock.day_ms(clock.next_month(month)) > first]:
            interval = warmup.INTERVALS[period]
            raise refuse("KLINE_INTERVAL_NOT_HELD", f"the market has not imported the {interval} klines of {', '.join(missing)}, which the "
                         "source declares; market follow imports them when it keeps the interval (its status names klines caught_up), else "
                         f"`market import-klines --month YYYY-MM --intervals {interval}`", missing=tuple(missing))


def stage_trial(ledger: db.LedgerProfile, workdir: Path, purpose: str, revision: Mapping, identity: Mapping,
                inspection: Mapping, inputs: Mapping, runner_argv: list[str], window: Mapping,
                binder: trials.Binder | None = None) -> tuple[int, list[str], list[tuple[Path, str, bool]]]:
    """Stage `workdir` for the source of `revision` (source, entry_class, source_sha256), then write the trial,
    its binding and its start receipt in one commit (ledger.open_trial); returns (trial ID, runner argv, runner
    mounts) for `execute`, which may start only after this returns. `workdir` is new: a refusal before the trial is
    written removes it, so the same --output may be given again (#4967); a stop or a lost connection while it
    is written leaves it, as the trial may have landed and is then sealed from it (replay.watchdog.left, #6313)."""
    seams.outlive_the_reader()
    _require_klines(identity, revision["source"], revision["entry_class"], inputs, window)
    try:
        coverage, argv, mounts = _prepare(workdir, revision["source"], revision["entry_class"],
                                          revision["source_sha256"], identity, inspection, inputs, runner_argv)
        opened = _write(ledger, lambda conn: trials.open_trial(
            conn, purpose, revision["source_sha256"], {**_built(identity), "inspection": dict(inspection)}, coverage,
            window, {"argv": list(argv), "workdir": str(workdir), "source_bytes": revision["source"]}, binder))
    except BaseException as exc:
        refused = isinstance(exc, Refusal) and exc.write_status == "not_written" and not db.is_lost(exc)
        if refused or not (workdir / execution.WORKDIR_MARKER).exists():
            shutil.rmtree(workdir, ignore_errors=True)
        raise
    return opened["trial_id"], argv, mounts


# Coverage, problems and execution

def input_coverage(workdir: Path, inputs: Mapping, inspection: Mapping) -> Path:
    """Write input-coverage.json (export receipts, input identity, effective configuration, membership)."""
    workdir = Path(workdir)
    receipts = {}
    for symbol in inputs["symbols"]:
        found = _read_json(Path(inputs["root"]) / symbol / registration_inputs.RECEIPT)
        receipts[symbol] = found if isinstance(found, dict) else {"status": "missing"}
    config = inspection.get("effective_config")
    if not isinstance(config, Mapping):
        config = {}
    value = {"format": COVERAGE_FORMAT, "input_identity": inputs["identity"], "effective_config": config,
             "membership": _read_json(Path(inputs["membership_file"])), "export_receipts": receipts}
    path = workdir / COVERAGE
    _write_json(path, value)
    return path


def audit_problems(workdir: Path, native_exit: int | None, audit_exit: int | None) -> list[dict]:
    """Invalidity reasons from the exit codes, the audit result and the structured runtime failures
    of a working directory (ledger.audit_problems on its regular files)."""
    workdir = Path(workdir)
    return problems.audit_problems(native_exit, audit_exit, paths.read_regular(workdir / problems.AUDIT_RESULT),
                                   paths.read_regular(workdir / problems.RUNTIME_ERRORS))


def _directory_report(directory: Path) -> dict:
    """report.directory_report: the sealed-run functions and criterion on an unsealed directory, marked
    unverified; a directory whose reports cannot be read reports why instead of refusing the replay."""
    from report import runs
    try:
        return runs.directory_report(directory, account=False)
    except Refusal as exc:
        return {"directory": str(directory), "exploration": True, "headline": None, "slices": None,
                "availability": {"economic_evidence_available": False, "reasons": [f"{exc.code}: {exc.message}"],
                                 "unverified": runs.UNVERIFIED},
                "limitations": [runs.UNVERIFIED]}


def _technical_report(directory: Path) -> dict:
    """report.technical_directory_report; a directory whose reports cannot be read reports why instead of
    refusing the replay (the problems list carries the failure)."""
    from report import runs
    try:
        return runs.technical_directory_report(directory)
    except Refusal as exc:
        return {"directory": str(directory), "unreadable": f"{exc.code}: {exc.message}"}


def _reports_complete(workdir: Path) -> bool:
    return all((workdir / REPORTS / name).is_file() and (workdir / REPORTS / name).stat().st_size > 0
               for name in execution.NATIVE_REPORTS)


def _memory_refusal(stage: str, exc: seams.MemoryLimit, write_status, memory: int | None = None) -> Refusal:
    return refuse("STAGE_MEMORY_LIMIT", f"the {stage} stage exceeded its memory limit of {container.memory_size(memory)} "
                                        f"and was killed (exit code {exc.exit_code})", write_status=write_status)


def container_name(ledger: db.LedgerProfile, trial_id: int, stage: str) -> str:
    """The container name of one stage of one trial (stopped by this name on an interrupt)."""
    return re.sub(r"[^A-Za-z0-9_.-]", "-", f"replay-{ledger.database}-trial-{trial_id}-{stage}")


def _stage(command: list[str], container: str, workdir: Path, name: str, left: float | None,
           timeout: float | None) -> int:
    """Run one stage's container to its end with its logs in `workdir`; the command's stop or the timeout ends it
    (seams.run; the timeout, which only an unrecorded replay sets, is refused REPLAY_TIMEOUT). Its start, end and the
    engine's progress lines go to this process's stderr after the container's name: the progress MCP's task_status
    reads."""
    out, err = StageLog(workdir / f"{name}.stdout.txt"), StageLog(workdir / f"{name}.stderr.txt", relay=container)
    print(f"{container}: started", file=sys.stderr, flush=True)
    try:
        code = seams.run(command, out, err, left)
        print(f"{container}: exited {code}", file=sys.stderr, flush=True)
        return code
    except subprocess.TimeoutExpired as exc:
        raise refuse("REPLAY_TIMEOUT", f"the replay exceeded its timeout of {timeout} s in stage {name}",
                     write_status="not_written") from exc
    finally:
        out.close()
        err.close()


def stage_stderr_tail(workdir: Path | str, stage: str, size: int = 1500) -> str:
    """The last lines of a stage's stderr in a replay's working directory that fit in `size` characters (a longer last
    line cut to its end), empty when it wrote none: what a caller that deletes the directory says first
    (paper.preparation.recovery_diverges)."""
    found = paths.read_regular(Path(workdir) / f"{stage}.stderr.txt")
    text = (found or b"").decode(errors="replace").rstrip()
    if len(text) <= size:
        return text
    cut = text[-size:]
    return cut[cut.find("\n") + 1:] if "\n" in cut else cut


def _audit_stage(workdir: Path) -> tuple[list[tuple[Path, str, bool]], list[str]]:
    """The auditor's mounts and arguments: the native reports and the coverage receipt in, audit/ out."""
    return ([(workdir / REPORTS, NATIVE_MOUNT, True), (workdir / COVERAGE, AUDIT_COVERAGE_MOUNT, True),
             (workdir / AUDIT, container.REPORTS, False)],
            ["--run", NATIVE_MOUNT, "--output", f"{container.REPORTS}/audit.json"])


# The fills a replay is reserved for before a run counted them: MONTH_FILLS for each contract in each month of its
# window, more than any measured (184), never fewer than ASSUMED_FILLS. A research run is reserved for PRECHECK_FILLS
# times the fills its cited precheck sealed, scaled to its own window and contracts: the smallest factor that all but
# one of the ledger's 58 runs stayed under (docs/plans/replay-reservation-by-size-20261224.zh.md).
MONTH_FILLS = 200
ASSUMED_FILLS = 20_000
PRECHECK_FILLS = 2


def reserved(inputs: Mapping, window: Mapping, tracks: tuple[str, ...], fills: int | None = None) -> int:
    """The bytes a replay of the exported `inputs` over `window` ({start, end} in UTC ns) reserves among the host's
    replays (`admitted`): what a history segment of its contracts, ticks and `fills` fills is limited to
    (replay.room.reservation). `fills`: a reproduction's sealed count, or a research run's from its precheck
    (`research_fills`); None before any run counted them. Its stages keep the whole limit
    (runtime.container.STAGE_MEMORY_BYTES) whatever it reserves, so none is killed for outgrowing this (owner decision
    2026-12-24, #6179)."""
    contracts = len(inputs["symbols"])
    if fills is None:
        months = clock.month_names(window["start"] // 10**6, window["end"] // 10**6)
        fills = max(ASSUMED_FILLS, MONTH_FILLS * contracts * len(months))
    return room.reservation(contracts, fills, 0, registration_runner.busiest_day(inputs, tracks))


def precheck_fills(conn: db.LedgerConnection, registration: Mapping, source_sha256: str) -> tuple[int, int, int] | None:
    """What the precheck `registration` cites for `source_sha256` sealed: (fills, trading nanoseconds, contracts);
    None when its capture counts no fills or none at all, or it traded no contract for no time."""
    review = next(point["source_review_id"] for point in registration["grid"] if point["source_sha256"] == source_sha256)
    cited = conn.one("SELECT t.trial_id, t.trade_start, t.trade_end, (SELECT COUNT(*) FROM trial_instrument i WHERE "
                     "i.trial_id = t.trial_id) AS contracts FROM source_review s JOIN trial t ON t.trial_id = s.trial_id "
                     "WHERE s.review_id = %s AND t.purpose = 'precheck'", (review,))
    if cited is None:
        return None
    fills = (execution.precheck_rows(conn, cited["trial_id"]) or {}).get("fills")
    traded = round((cited["trade_end"] - cited["trade_start"]).total_seconds() * 10**9)
    return (fills, traded, cited["contracts"]) if fills and traded > 0 and cited["contracts"] else None


def research_fills(counted: tuple[int, int, int] | None, window: Mapping, contracts: int) -> int | None:
    """The fills a research run of `contracts` contracts over `window` is reserved for (`reserved`): PRECHECK_FILLS
    times those its cited precheck sealed (`counted`, `precheck_fills`), as many for each contract in each trading day
    as the precheck made for one of its own in one of its own, never fewer than the precheck's for fewer contracts or
    a shorter window; None, a first replay's estimate, when the precheck counted none."""
    if counted is None:
        return None
    fills, traded, traded_contracts = counted
    return math.ceil(PRECHECK_FILLS * fills * max(1.0, (window["end"] - window["trade_start"]) / traded)
                     * max(1.0, contracts / traded_contracts))


@contextlib.contextmanager
def admitted(ledger: db.LedgerProfile, label: str, need: int = container.STAGE_MEMORY_BYTES) -> Iterator[container.Held]:
    """Holds room for one replay, its identity probe and its stages, `need` bytes (`reserved`; the whole stage limit,
    runtime.container.STAGE_MEMORY_BYTES, for one nothing sizes), among the replays every process on this host runs
    (replay.room): while those running leave none, it waits, saying so on stderr (a task's progress), in arrival order,
    and starts once they do, or once none runs. SIGTERM ends the wait as SIGINT does; nothing has been written then.
    Gives the room held, which the replay's containers say."""
    reservations = room.Reservations(ledger, seams.current.memory)
    with contextlib.ExitStack() as held:
        with seams.stopping():
            held.enter_context(reservations.hold(
                label, "room", reservations.fits(need), lambda _: reservations.says(need), room.POLL))
        yield container.Held(reservations.label, need)


def _unwatched() -> None:
    pass


def _inputs(identity: Mapping, mounts: list, stage: str) -> list:
    """A stage's mounts with the market export read from its inputs volume on Docker Desktop (runtime.inputs)."""
    return [(seams.current.inputs(identity, host, stage) if target == registration_runner.MARKET_ROOT else host,
             target, readonly) for host, target, readonly in mounts]


def execute(ledger: db.LedgerProfile, trial_id: int, identity: Mapping, mounts: list[tuple[Path, str, bool]],
            workdir: Path, runner_args: list[str], purpose: str, *, held: container.Held, table_hashes: bool = False,
            memory: int | None = None) -> tuple:
    """Run the runner, then (with every report present) the auditor and the fingerprint, each in its
    own named container of one image; seal what its process record holds, on a connection of its own: no ledger
    connection spans the containers, so a ledger restart while they run does not stop the seal.

    An interrupt (SIGINT, or SIGTERM from a host restart or `kill`) stops the running container and is sealed as
    interrupted, so the trial stays retryable; a SIGKILL, which no handler sees (a host's Stop of the process
    group), is stopped and sealed the same way by replay.watchdog once this process has ended. A capture keeps
    the head and tail of an oversized log and the first findings of an oversized audit result; a research or
    history capture still over its limit is stored as an invalid run before the refusal (or the replay's own
    failure) is raised. Each stage's memory limit is `memory` bytes (default runtime.container.STAGE_MEMORY),
    in the room `held` (`admitted`, or a history segment's).
    """
    workdir = Path(workdir)
    layout = LAYOUT
    process = execution.first_record(trial_id, purpose, runner_args)
    stages = process["stages"]
    outcome = {"kind": "completed", "detail": None}
    native_exit, audit_exit = None, None

    def record():
        _write_json(workdir / execution.PROCESS, process)

    def run(name: str, module: str, stage_mounts: list, argv: list[str]) -> int:
        named = container_name(ledger, trial_id, name)
        command = seams.current.container_command(dict(identity), _inputs(identity, stage_mounts, named), module,
                                                  list(argv), named, memory=memory, held=held)
        process["commands"][name] = command
        stages[name] = {"state": "started", "exit_code": None}
        record()
        try:
            code = _stage(command, named, workdir, name, None, None)
        except seams.MemoryLimit as exc:
            stages[name] = {"state": "exited", "exit_code": exc.exit_code}
            record()
            raise _memory_refusal(name, exc, "written", memory) from exc
        stages[name] = {"state": "exited", "exit_code": code}
        record()
        return code

    failed = False
    record()  # before the watch, which seals from it
    try:
        sealed = seams.current.watch(ledger, trial_id, workdir,
                                     [container_name(ledger, trial_id, name) for name in stages], table_hashes)
    except Exception as exc:  # the replay and its own seal go on; only a kill would then leave the trial unsealed
        print(f"trial {trial_id}'s watch did not start ({type(exc).__name__}: {exc})", file=sys.stderr)
        sealed = _unwatched
    with seams.stopping():
        try:
            native_exit = run("native", layout["runner_module"], mounts, list(runner_args))
            if _reports_complete(workdir):
                audit_exit = run("audit", layout["audit_module"], *_audit_stage(workdir))
                run("fingerprint", layout["fingerprint_module"], [
                    (workdir / REPORTS, NATIVE_MOUNT, True), (workdir / FINGERPRINT, container.REPORTS, False)],
                    ["--run", NATIVE_MOUNT, "--output", f"{container.REPORTS}/fingerprint.json"])
        except BaseException as exc:
            failed = True
            interrupted = isinstance(exc, (KeyboardInterrupt, SystemExit))
            detail = (f"{exc.code}: {exc.message}" if isinstance(exc, Refusal)
                      else f"SystemExit: {128 + signal.SIGTERM}" if seams.terminated(exc)  # as it leaves the block
                      else f"{type(exc).__name__}: {exc}")
            outcome = {"kind": "interrupted" if interrupted else "host_failure", "detail": detail}
            raise
        finally:
            told = True  # whether the watch is told that nothing is left to seal; it outlives this process if not
            # A stopped replay asks an absent ledger once (one connection's patience), not for an hour: the watch does.
            patience = 0 if outcome["kind"] == "interrupted" else None
            try:  # sealed from the process record, as replay.watchdog seals: an interrupt can stop this process
                # while it writes one (the record keeps the stage as started), so the record, not `stages`, is what ran
                recorded = json.loads((workdir / execution.PROCESS).read_text(encoding="utf-8"))["stages"]
                told = False
                try:
                    _write(ledger, lambda conn: execution.seal_capture(
                        conn, trial_id, workdir, recorded, outcome, table_hashes=table_hashes), patience)
                except Refusal as refusal:
                    message = refusal.message
                    if refusal.code == "EXECUTION_CAPTURE_LIMIT" and purpose in trials.RUN_PURPOSES:
                        _write(ledger, lambda conn: trials.ingest_capture_refusal(
                            conn, trial_id, message), patience)
                    told = not db.is_lost(refusal)
                    raise
                told = True
            except Refusal as refusal:
                if db.is_lost(refusal) and not server.may_run(server.service_config(ledger.service_root) or {}):
                    # The watch asks a stopped server of this host only once, as this process did.
                    print(f"trial {trial_id} is not sealed, since the ledger service was stopped. Start it again, then "
                          f"seal the trial as interrupted with `python -m replay.watchdog --left LEDGER {workdir}` "
                          "(LEDGER as --ledger takes it)", file=sys.stderr)
                if not failed:
                    raise
                print(f"execution capture of trial {trial_id} was refused ({refusal.code}): {refusal.message}",
                      file=sys.stderr)
            finally:
                if told:
                    sealed()
    return native_exit, audit_exit


# Replays that are no trial

@dataclass(frozen=True, kw_only=True)
class Unrecorded:
    """What a replay that is no trial replays, and how: a source's class on the image `runtime`, by the runner
    arguments `argv`, on `market` at market day `at`. `name` prefixes the stage containers; `membership_end` is where
    the strategy's membership ends (registration.inputs.market_inputs), `terms_day` the market day of its contract terms (a Live run's own,
    market.export_catalogs), `settlements` the contracts its Paper run settled, `notices` when its run
    gave each contract's PRE_CLOSE (the same); each stage's memory limit is `memory` bytes (default runtime.container.STAGE_MEMORY) and
    `timeout` the seconds the stages have together."""
    market: Mapping
    at: str | None
    source: bytes
    entry_class: str
    runtime: str
    argv: list[str]
    name: str
    timeout: float | None = None
    membership_end: int | None = None
    memory: int | None = None
    terms_day: str | None = None
    settlements: Mapping[str, tuple[int, str]] | None = None
    notices: Mapping[str, int] | None = None

    def deadline(self) -> float | None:
        return None if self.timeout is None else time.monotonic() + self.timeout

    def export(self) -> dict:
        """Its inputs, exported fresh, so that they go with it (registration.inputs.cleanup): on the Paper host the
        temporary directory persists."""
        return _export(self.market, self.at, self.argv, True, None, self.membership_end, self.terms_day,
                       self.settlements, self.notices)[1]

    def inspect(self, identity: Mapping, exported: Mapping) -> Mapping:
        return registration_seams.current.inspect_runtime(identity, list(self.argv), exported, None,
                                                          unrecorded(self.memory))

    def prepare(self, output: Path, identity: Mapping, inspection: Mapping, exported: Mapping) -> tuple[list[str], list]:
        """Its working directory `output` (_prepare): (runner argv, runner mounts)."""
        return _prepare(output, self.source, self.entry_class, hashlib.sha256(self.source).hexdigest(), identity,
                        inspection, exported, self.argv)[1:]


def replay_unrecorded(given: Unrecorded, output: Path) -> dict:
    """Replay `given` into `output` (a new temporary directory) as every replay does (pinned image, exported
    inputs, probed configuration, coverage receipt, runner and auditor), but as no trial: nothing reaches a
    ledger. crosscheck.comparison calls it (`paper compare`, `live compare` and Live's daily comparison), whose
    source, image, contracts and window come from a Paper or Live run's declaration (user decision 2026-10-26), and
    live.wallet_replay, with a sealed run's window on a Live run's contracts and balance. A stage killed below the whole memory
    limit is replayed again at once at it, into `output`-full, as a research history test's segment is
    (replay.history). SIGTERM stops the running stage as SIGINT does."""
    try:
        return _unrecorded(given, output)
    except Refusal as exc:
        if exc.code != "STAGE_MEMORY_LIMIT" or given.memory is None or given.memory >= container.STAGE_MEMORY_BYTES:
            raise
    return _unrecorded(replace(given, memory=None), output.with_name(output.name + "-full"))


def unrecorded(memory: int | None) -> container.Held:
    """What the containers of an unrecorded replay whose stages are limited to `memory` bytes run in: the room no place
    has, at that limit. It holds no reservation and waits for none, and every place counts it."""
    return container.Held(container.UNRECORDED, container.STAGE_MEMORY_BYTES if memory is None else memory)


def _unrecorded(given: Unrecorded, output: Path) -> dict:
    output = paths.temporary_path(output)
    identity = registration_seams.current.resolve_runtime(given.runtime)
    with seams.stopping():
        exported = None
        try:
            exported = given.export()
            argv, mounts = given.prepare(output, identity, given.inspect(identity, exported), exported)
            deadline = given.deadline()
            native_exit = unrecorded_stage(given, output, identity, "native", mounts, argv, deadline)
            return audited(given, output, identity, native_exit, deadline)
        finally:
            registration_inputs.cleanup(exported)


def unrecorded_stage(given: Unrecorded, output: Path, identity: Mapping, stage: str, mounts: list, argv: list[str],
                     deadline: float | None) -> int:
    """Run one stage (native or audit) of an unrecorded replay in `output` to its end; its exit code."""
    left = None if deadline is None else max(1.0, deadline - time.monotonic())
    named = re.sub(r"[^A-Za-z0-9_.-]", "-", f"{given.name}-{stage}")
    module = LAYOUT["runner_module" if stage == "native" else "audit_module"]
    command = seams.current.container_command(identity, _inputs(identity, mounts, named), module, list(argv), named,
                                              memory=given.memory, held=unrecorded(given.memory))
    try:
        return _stage(command, named, output, stage, left, given.timeout)
    except seams.MemoryLimit as exc:
        raise _memory_refusal(stage, exc, "not_written", given.memory) from exc


def audited(given: Unrecorded, output: Path, identity: Mapping, native_exit: int | None,
            deadline: float | None) -> dict:
    """An unrecorded replay's result: its reports in `output` (with every report present) audited."""
    audit_exit = (unrecorded_stage(given, output, identity, "audit", *_audit_stage(output), deadline)
                  if _reports_complete(output) else None)
    found = audit_problems(output, native_exit, audit_exit)
    return {"status": "passed" if not found else "invalid", "problems": found, "path": str(output)}


# Explorations and prechecks

def _check_window(ledger: db.LedgerProfile, market, at: str | None, line: str | None, runner_argv: list[str]) -> None:
    """ledger.lines.check_replay_window for an explore or precheck replay, before anything is exported or written."""
    inputs = registration_runner.runner_inputs(list(runner_argv))
    source = registration_seams.current.market(market)
    market_day = source.resolve_day(at)
    _, latest = source.days(market_day)
    covered = None
    if line is None:
        symbols = inputs["selection"].get("symbols")
        covered = lines.covered_from(None if symbols is None else list(symbols), source.universe_month(market_day),
                                     [source.track_months(market_day, table) for table in lines.required_tables(inputs["tracks"])])
    with db.connect(ledger, "reader") as conn:
        lines.check_replay_window(conn, line, inputs["window"]["trade_start"], inputs["window"]["end"], latest,
                                  covered)


def explore(ledger: db.LedgerProfile, market, at: str | None, strategy_file: Path, strategy_class: str, output: Path,
            runtime: str | None, runner_argv: list[str], line: str) -> dict:
    """Replay an unpublished strategy file into a new temporary directory, trading inside the open `line`'s
    development period; the ledger keeps the trial, its start receipt and its execution capture."""
    output = paths.temporary_path(output)
    if not isinstance(strategy_class, str) or not strategy_class.isidentifier():
        raise refuse("ENTRY_CLASS_INVALID", f"{strategy_class!r} is not one Python class name")
    _check_window(ledger, market, at, line, runner_argv)
    source = Path(strategy_file).read_bytes()
    revision = {"source": source, "entry_class": strategy_class, "source_sha256": hashlib.sha256(source).hexdigest()}
    identity = registration_seams.current.resolve_runtime(runtime)
    pairing.check(identity)
    exported = None
    try:
        runner, exported = _export(market, at, runner_argv, False, ledger)
        with admitted(ledger, "the exploration", reserved(exported, runner["window"], runner["tracks"])) as held:
            inspection = registration_seams.current.inspect_runtime(identity, list(runner_argv), exported, None, held)
            registration_seams.current.require_ci_build(dict(identity), dict(inspection))
            trial_id, argv, mounts = stage_trial(ledger, output, "explore", revision, identity, inspection, exported,
                                                 runner_argv, runner["window"])
            found = audit_problems(output, *execute(ledger, trial_id, identity, mounts, output, argv, "explore",
                                                    held=held))
        return {"purpose": "explore", "status": "passed" if not found else "invalid", "problems": found,
                "path": str(output), "trial_id": trial_id, "image_ref": identity["image_ref"],
                "market": exported["identity"], "metrics": _directory_report(output)}
    finally:
        registration_inputs.cleanup(exported)


def precheck(ledger: db.LedgerProfile, market, at: str, candidate: str, runtime: str | None, runner_argv: list[str],
             output: Path, line: str | None = None) -> dict:
    """A declared native precheck of a published candidate, trading inside `line`'s development period, or
    without a line (a start candidate's) inside the one a line opened today would get; nothing starts before its
    trial commits."""
    with db.connect(ledger, "reader") as conn:
        revision = strategies.read_candidate(conn, candidate)
    output = paths.temporary_path(output)
    _check_window(ledger, market, at, line, runner_argv)
    window = registration_runner.runner_inputs(list(runner_argv))["window"]
    trading_days = (window["end"] - window["trade_start"]) / (86_400 * 10**9)
    if trading_days > source_precheck.PRECHECK_MAX_DAYS:
        raise refuse("PRECHECK_WINDOW_TOO_LONG", f"the trading window is {trading_days:g} days; a precheck trades at "
                                                 f"most {source_precheck.PRECHECK_MAX_DAYS}",
                     missing=("--end",), expected=f"at most {source_precheck.PRECHECK_MAX_DAYS} trading days")
    identity = registration_seams.current.resolve_runtime(runtime)
    pairing.check(identity)
    exported = None
    try:
        runner, exported = _export(market, at, runner_argv, True, ledger)
        exposure = {"trading_days": trading_days, "maximum_exempt_days": source_precheck.PRECHECK_MAX_DAYS,
                    "note": "Only this registration's cited precheck with matching source, runtime, inputs and "
                            "configuration, and the one whose review failed on activity alone before it, can be "
                            "exempt; a technical pass alone does not grant exemption."}
        with admitted(ledger, "the precheck", reserved(exported, runner["window"], runner["tracks"])) as held:
            inspection = registration_seams.current.inspect_runtime(identity, list(runner_argv), exported, None, held)
            registration_seams.current.require_ci_build(dict(identity), dict(inspection))
            config_sha256 = trials.comparable_config_sha256(inspection.get("effective_config"))
            trial_id, argv, mounts = stage_trial(ledger, output, "precheck", revision, identity, inspection, exported,
                                                 runner_argv, runner["window"])
            found = audit_problems(output, *execute(ledger, trial_id, identity, mounts, output, argv, "precheck",
                                                    held=held))
        return {"purpose": "precheck", "trial_id": trial_id,
                "source_sha256": revision["source_sha256"], "image_ref": identity["image_ref"],
                "export_sha256": exported["identity"]["export_content_sha256"],
                "comparable_config_sha256": config_sha256,
                "status": "passed" if not found else "failed", "problems": found, "path": str(output),
                "technical": _technical_report(output), "scope": PRECHECK_SCOPE,
                "exposure_exemption": exposure}
    finally:
        registration_inputs.cleanup(exported)


# Sealed research replays

def run(ledger: db.LedgerProfile, market, at: str | None, strategy: str, runtime: str | None, runner_argv: list[str],
        registration: int, output: Path | None = None) -> dict:
    """A sealed research replay of a published candidate on its research `registration`, stored as a run;
    `output` (new, under the temporary root) keeps its working directory as a cache. Without `at` or `runtime`, it
    reads the market day or runs the runtime image its registration pins."""
    if output is not None:
        output = paths.temporary_path(output)
    pairing.require_pair()
    with db.connect(ledger, "writer") as conn:
        revision = strategies.read_candidate(conn, strategy)
        found, _ = register.require_grid_point(conn, registration, revision["source_sha256"], binding=False)
        registered = found["execution"]
        counted = precheck_fills(conn, found, revision["source_sha256"])
        at = str(registered["market_day"]) if at is None else at
        runtime = registered["image_ref"] if runtime is None else runtime
    exported = None
    try:
        runner, exported = _export(market, at, runner_argv, True, ledger)
        sealed = seal(ledger, revision, runtime, exported, runner_argv, registration, output=output,
                      fills=research_fills(counted, runner["window"], len(exported["symbols"])))
    finally:
        registration_inputs.cleanup(exported)
    return {"purpose": "research", "strategy": strategy, **sealed}


def seal(ledger: db.LedgerProfile, revision: Mapping, runtime: str | None, inputs: Mapping, runner_argv: list[str],
         registration: int | None, *, output: Path | None = None, history: int | None = None,
         comparable_config: str | None = None, memory: int | None = None, fills: int | None = None) -> dict:
    """Bind, execute and store one sealed replay: of a research registration or the closing history test of the
    line `history`; the working directory is deleted once stored unless it
    is `output` (new, under the temporary root), kept as a cache that report.runs.tables_of checks against the
    sealed capture. A history segment gives the comparable configuration hash of the run it replays
    (trials.comparable_config_sha256), which the probed configuration must have, and may give its stages a
    `memory` limit in bytes below runtime.container.STAGE_MEMORY (replay.room.reservation). A research run holds
    room for `fills` fills (`research_fills`; None: a first replay's estimate).

    The ledger derives the run's status from the sealed capture (ledger.ingest_run); this entry adds
    only what the host saw outside it (inputs changed during the replay).
    """
    if (registration is None) == (history is None):
        raise refuse("REGISTRATION_REQUIRED", "give exactly one of a research registration or a history line",
                     expected="registration xor history")
    checkout = registration_seams.current.checkout()
    metrics.product_commit(checkout)  # a passed run records it; outside a checkout this raises before any trial
    # A registration's or a history segment's image, which the registration pinned (the pair when it registered in the
    # image, register.register): a line keeps it across an upgrade that changes the pair.
    identity = registration_seams.current.resolve_runtime(runtime)
    runner = registration_runner.runner_inputs(list(runner_argv))
    if output is not None:
        workdir = paths.temporary_path(output)
        workdir.mkdir(mode=0o700, parents=True)
    else:
        workdir = Path(tempfile.mkdtemp(prefix="replay-run-", dir=WORK_ROOT))
    try:
        source_sha256 = revision["source_sha256"]
        binder: trials.Binder
        if registration is not None:
            purpose, binder = "research", register.Binder(registration, source_sha256)
        else:
            assert history is not None  # REGISTRATION_REQUIRED above refuses neither or both
            purpose, binder = "history", lines.HistoryBinder(history)
        # A history segment holds the room replay.history took for it at its own limit.
        segment = container.Held(room.label(ledger), memory or container.STAGE_MEMORY_BYTES)
        with (admitted(ledger, "the research run", reserved(inputs, runner["window"], runner["tracks"], fills))
              if history is None else contextlib.nullcontext(segment) as held,
              seams.stopping() as stop):
            inspection = registration_seams.current.inspect_runtime(identity, list(runner_argv), inputs, memory, held)
            found_config = trials.comparable_config_sha256(inspection.get("effective_config"))  # malformed: refused here
            if comparable_config is not None and found_config != comparable_config:
                raise refuse("REPRODUCTION_CONFIG_DIFFERS", "the effective configuration differs from the one of the "
                                                            "run this history segment replays",
                             missing=("effective_config",))
            stop.note()  # a stop once the trial is written ends its first stage, so that execute seals it (#6313)
            trial_id, argv, mounts = stage_trial(ledger, workdir, purpose, revision, identity, inspection, inputs,
                                                 runner_argv, runner["window"], binder)
            try:
                execute(ledger, trial_id, identity, mounts, workdir, argv, purpose, memory=memory,
                        held=held)
            except Refusal as exc:
                if exc.code != "EXECUTION_CAPTURE_LIMIT":
                    raise
                message = exc.message
                stored = _write(  # execute stored the invalid run before it raised
                    ledger, lambda conn: trials.ingest_capture_refusal(conn, trial_id, message))
                print(f"replay directory kept for diagnosis (capture refused for size): {workdir}", file=sys.stderr)
                return {"trial_id": trial_id, "image_ref": identity["image_ref"], "status": stored["status"],
                        "failure_reasons": stored["failure_reasons"], "ledger_commit": stored["ledger_commit"]}
        host = []
        if (registration_inputs.export_fingerprint(inputs, semantic=False)["export_content_sha256"]
                != inputs["export_bytes_sha256"]):  # since market_inputs wrote it, however long a history test held it
            host.append(problems.reason("INPUTS_CHANGED", "exported inputs changed during the replay",
                                        "export_content_sha256"))
        stored = _write(ledger, lambda conn: trials.ingest_run(
            conn, trial_id, workdir, inputs["identity"], host_reasons=host, checkout=checkout))
    except BaseException:
        if (workdir / execution.WORKDIR_MARKER).exists():
            print(f"replay directory kept for diagnosis: {workdir}", file=sys.stderr)
        else:  # no trial was written: nothing in it to diagnose or to seal
            shutil.rmtree(workdir, ignore_errors=True)
        raise
    found = {"trial_id": trial_id, "status": stored["status"],
             "failure_reasons": stored["failure_reasons"], "image_ref": identity["image_ref"],
             "ledger_commit": stored["ledger_commit"]}  # the commit that sealed the run (trials.ingest_run)
    if output is None:
        shutil.rmtree(workdir, ignore_errors=True)
        return found
    return {**found, "path": str(workdir)}
