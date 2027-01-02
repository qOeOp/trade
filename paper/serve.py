"""The paper daemon (`paper serve`): one Paper database's runs over HTTP, for the trade IDE's Paper panel.
Candidates and their last research replay are read on the research ledger (default: the active one). The market is
read only by command line children (`paper defaults`), so this long-lived process holds no market
reader (pyarrow, numpy, pandas) and no Nautilus (#4901).

It listens on loopback only, or inside a container on the container's own address, which only the
compose network reaches (docs/plans/paper-compose-deployment.zh.md); the IDE service in front proxies
``/api/paper/`` to it and adds the page's
token (ide/research_graph/serve.py). Reads happen here: the runs with their readings so far, a
run's journal as it grows, a version's last research replay. Every write (start, stop, seal, delete) is the
command line ``python -m cli.main paper …`` in this process's environment, so the Paper database is
written only through it. Explicit ends are sealed. An interrupted runner resumes the same unsealed
run only from a verified native checkpoint; an unavailable recovery point remains stopped, with its
account and originals retained. A recovery never silently starts another account.

A comparison (`paper compare`) runs the command line in the background into the temporary
directory and is read back from there; it writes nothing to either database. Only a run's latest output is kept.

A request's Host must be an allowed one; a browser request from another origin is refused, and a POST
carries JSON, which a page elsewhere cannot send without a preflight this server never answers.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import parse_qs, urlsplit

from deploy.release_host import printed_refusal
from engine.config import ACCOUNT_CONTRACT, SYMBOL, instrument_id
from engine.membership import Tries, month_due
from ledger import db, paper as records
from shared import leftovers
from shared.exec_ssh import MATERIAL_BODY, Remote, RemoteRefusal, send as send_over_ssh
from shared.http import Server, body_length, encode, send_json, trusted
from shared.errors import Refusal
from shared.failures import FAILURES, read_failures
from shared.refusals import refuse
from shared.version import product_version
from paper import machines, parity, preparation, remote_start, runs
from paper.comparisons import SILENT_SECONDS, Failure, Keeper, Requested, sweep, watched
from paper.stream import Stream
from paper.journal import Cursor, Journal, readings


PREFIX = "/api/paper"
BODY_LIMIT = 64 * 1024  # but a start another computer prepared carries its source: shared.exec_ssh.MATERIAL_BODY
LIST_SECONDS = 2.0  # how long a runs listing is reused
SEAL_SECONDS = 15.0  # between looks for runs that ended on their own
ORPHAN_SECONDS = 600  # a declared run with no containers this long after its start is sealed
CLI_SECONDS = 900
DEFAULTS_SECONDS = 180  # an uncalibrated example value: a page's start form waits on it, a minute for a pool as a month begins (market.universe.begun)
CLEAR_SECONDS = 2  # between tries of clear_checks
MONTHS_SECONDS = 60  # between looks for a run whose next month of membership is due
LOOPBACK = ("127.0.0.1", "::1", "localhost")
# Docker writes this file into every container: there the daemon may listen beyond loopback.
CONTAINER_MARK = Path("/.dockerenv")
START_ID = re.compile(r"paper-web:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
STREAM = re.compile(rf"{PREFIX}/runs/(\d+)/(stream|part|stop|resume|logs|compare|delete)\Z")
# The comparison here of a sealed run of a registered remote machine (Requested.compare, machine).
REMOTE_COMPARE = re.compile(rf"{PREFIX}/remote/([a-z0-9-]+)/runs/(\d+)/compare\Z")
# A start on a registered remote machine, and its answer looked up by operation ID (paper.remote_start).
REMOTE_START = re.compile(rf"{PREFIX}/remote/([a-z0-9-]+)/(runs|starts)\Z")
# Registering and removing a remote machine, the page's user alone (paper.machines).
MACHINE = re.compile(rf"{PREFIX}/machines/([a-z0-9-]+)/(confirm|remove)\Z")
# A sealed run's records, read back by a workstation that compares it (paper.remote).
RECORDS = re.compile(rf"{PREFIX}/runs/(\d+)/records(?:/(\d+)/(\d+))?\Z")


OUTLINE = 120  # points of a listed run's equity: a phone's run page draws them, the stream has every minute


def outline(path: list[list]) -> list[list]:
    """At most OUTLINE points of `path`, evenly spaced over it, its first and last kept."""
    if len(path) <= OUTLINE:
        return path
    step = (len(path) - 1) / (OUTLINE - 1)
    return [path[round(index * step)] for index in range(OUTLINE)]


def listing(found: dict) -> dict:
    """The runs as the page polls them: a run's equity path, which only grows, is left to its stream; the
    listing has its outline."""
    return found | {"runs": [run | {"readings": {key: value for key, value in run["readings"].items() if key != "equity"}
                                        | {"outline": outline(run["readings"]["equity"])}}
                             if "readings" in run else run for run in found["runs"]]}


def held(directory: Path) -> dict | None:
    """The open positions and working orders of the runner's last state.json, or None before one is written."""
    try:
        state = json.loads((directory / "state.json").read_text())
    except (FileNotFoundError, ValueError):
        return None
    if not isinstance(state, dict):
        return None
    return {"minute_ns": state.get("minute_ns"), "positions": state.get("positions") or [],
            "orders": state.get("orders") or []}


class Daemon:
    def __init__(self, ledger: str | None, market: str | None, product: Path, runtime: str | None = None,
                 research: str | None = None, release_route: Path | None = None, release_name: str | None = None,
                 remote: Path | None = None):
        self.ledger, self.market, self.product, self.runtime = ledger, market, product, runtime
        self.remote = remote  # where remote machines are registered (shared.exec_ssh), if this controller has any
        self.machines = machines.Machines(remote)
        self.profile = db.profile(ledger, holds="paper")
        self.research_profile = db.profile(research)
        # How the start command names the research ledger: as given, else the active one's profile name.
        self.research = research or self.research_profile.name
        self.lock = threading.Lock()
        self.reading = threading.Lock()
        self.starting: set[str] = set()
        self.sending: dict[str, dict] = {}  # starts on remote machines under way here: operation -> {machine, candidate, op_id}
        self.accepting: set[str] = set()  # the operations of the starts under way here, `sending`'s apart
        self.stopping: set[int] = set()
        self.asking: dict[int, threading.Lock] = {}  # a run's stop request, not the daemon's lock: its duplicates wait
        self.journals: dict[int, Journal] = {}
        self.listed: tuple[float, dict] | None = None
        self.sealed_readings: dict[tuple[int, object], dict] = {}
        self.comparisons = Keeper(self)  # every `paper compare`, for its two callers:
        self.requested = Requested(self)  # those the page asks for
        self.parity = parity.Gate(self)  # Gate B: each running run compared with its replay on run days 1, 2, 4, 8, … (paper.parity.due)
        self.recovery_failures: dict[int, dict] = {}
        self.month_failures: dict[int, str] = {}
        self.month_tries = Tries()
        self.release_route, self.release_name = release_route, release_name

    def active(self) -> bool:
        from paper.release import selected
        return selected(self.release_route, self.release_name)

    # Writes: the command line

    def cli(self, *argv: str, timeout: float = CLI_SECONDS, paper: bool = True,
            run: Callable[..., subprocess.CompletedProcess] | None = None) -> dict:
        """What a `paper` command answers. `run`: in place of subprocess.run (paper.comparisons.watched)."""
        command = [sys.executable, "-m", "cli.main", "paper", *argv, *(["--ledger", self.ledger] if self.ledger and paper else [])]
        try:
            done = (run or subprocess.run)(command, cwd=self.product, capture_output=True, text=True, timeout=timeout,
                                           check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Failure(500, "PAPER_FAILED", f"paper {argv[0]} failed: {type(exc).__name__}") from exc
        if done.returncode:
            if (refusal := printed_refusal(done.stderr)) is None:
                raise Failure(500, "PAPER_FAILED", (done.stderr or done.stdout).strip()[-2000:])
            raise Failure.refused(refusal)
        try:
            found = json.loads(done.stdout)
        except ValueError:
            raise Failure(500, "PAPER_FAILED", (done.stderr or done.stdout).strip()[-2000:]) from None
        self.listed = None
        return found

    def start(self, body: dict, machine: str | None = None) -> dict:
        """Start a run here, or on the registered `machine`; or here the one another computer prepared (`prepared`)."""
        if "prepared" in body:
            return self.receive(body)
        candidate, symbols, universe, operation = (body.get(k) for k in ("candidate", "symbols", "universe", "op_id"))
        if operation is not None and (not isinstance(operation, str) or not START_ID.fullmatch(operation)):
            raise Failure(400, "USAGE_ERROR", "op_id is paper-web:<UUID v4>")
        if not isinstance(candidate, str) or not candidate:
            raise Failure(400, "USAGE_ERROR", "the body names a candidate")
        if universe not in (None, "pool") or (symbols is not None and (
                universe is not None or not isinstance(symbols, list) or not symbols
                or not all(isinstance(s, str) and SYMBOL.fullmatch(s) for s in symbols))):
            raise Failure(400, "USAGE_ERROR", "symbols are Binance symbols such as BTCUSDT, or universe is pool")
        remote, one = [], operation or f"paper-web:{uuid.uuid4()}"
        if machine is not None:
            remote = ["--remote", str(self.registered(machine).key.parent)]
        with self.starts(candidate, one, machine):
            scope = ["--universe", "pool"] if universe else ["--symbols", *symbols] if symbols else []
            runtime = ["--runtime", self.runtime] if self.runtime else []
            argv = ["start", "--candidate", candidate, *scope, *self.market_args(), *(remote or runtime),
                    *(["--op-id", one] if operation or remote else []), "--research-ledger", self.research]
            if not remote:
                return self.cli(*argv, timeout=SILENT_SECONDS, run=watched)
            try:
                return self.cli(*argv, paper=False, timeout=SILENT_SECONDS, run=watched)
            except Failure as failed:  # what a caller that named no operation looks the start up by
                failed.body["operation_id"] = one
                if failed.body["code"] == "PAPER_FAILED":
                    failed.body.setdefault("write_status", "unknown")
                raise

    @contextmanager
    def starts(self, candidate: str, operation: str, machine: str | None = None):
        """Hold a start of `candidate` while it runs: a source has one run on a machine, and a lost answer is looked up."""
        with self.lock:
            if any(found["candidate"] == candidate and found["machine"] == machine for found in self.sending.values()) \
                    if machine else candidate in self.starting:
                raise Failure(409, "PAPER_RUN_ACTIVE", f"{candidate} is already starting" + (f" on {machine}" if machine else ""))
            if machine:
                self.sending[operation] = {"machine": machine, "candidate": candidate, "op_id": operation}
            else:
                self.starting.add(candidate)
                self.accepting.add(operation)
        try:
            yield
        finally:
            with self.lock:
                if machine:
                    self.sending.pop(operation, None)
                else:
                    self.starting.discard(candidate)
                    self.accepting.discard(operation)
                self.listed = None

    def require_execution(self) -> None:
        """Only a remote machine takes what another computer prepared: the one that registers machines prepares its own
        starts, so nothing there passes over the research ledger and the recovery check."""
        if self.remote is not None:
            raise Failure(400, "USAGE_ERROR", "this computer prepares its own starts: name a candidate")

    def registered(self, machine: str) -> Remote:
        try:
            return Remote.load(self.remote, machine)
        except RemoteRefusal as exc:
            raise machines.refused(exc) from None

    def receive(self, body: dict) -> dict:
        """Start here what another computer prepared (paper.remote_start.receive), in a child as every start."""
        self.require_execution()
        operation, prepared = body.get("op_id"), body["prepared"]
        candidate = prepared.get("candidate") if isinstance(prepared, dict) else None
        if set(body) != {"op_id", "prepared"} or not isinstance(operation, str) or not START_ID.fullmatch(operation) \
                or not isinstance(candidate, str) or not candidate:
            raise Failure(400, "USAGE_ERROR", "a prepared start is {op_id: paper-web:<UUID v4>, prepared}")
        with self.starts(candidate, operation), self.given(prepared) as path:
            return self.cli("start", "--prepared", path, "--op-id", operation,
                            *(["--runtime", self.runtime] if self.runtime else []))

    @contextmanager
    def given(self, value):
        """A file of the temporary directory holding `value`, for a child to read."""
        with tempfile.NamedTemporaryFile("w", prefix="trade-paper-given-", suffix=".json") as file:
            json.dump(value, file)
            file.flush()
            yield file.name

    def remote_start_result(self, machine: str, operation: str) -> dict:
        """A start on `machine` by its operation ID: its run, or whether it is still under way here or there."""
        if not START_ID.fullmatch(operation):
            raise Failure(400, "USAGE_ERROR", "op_id is paper-web:<UUID v4>")
        if operation in self.sending:
            return {"run": None, "starting": True}
        try:
            status, found = send_over_ssh(self.registered(machine), "GET", f"{PREFIX}/starts?op_id={operation}", None,
                                          seconds=60, connect=8)
        except RemoteRefusal as exc:
            raise machines.refused(exc) from None
        if status != 200 or "run" not in found:
            raise Failure(502, "EXEC_RESPONSE_UNKNOWN", f"{machine} did not say whether this start is its run.")
        return found

    def start_result(self, operation: str) -> dict:
        if not START_ID.fullmatch(operation):
            raise Failure(400, "USAGE_ERROR", "op_id is paper-web:<UUID v4>")
        starting = operation in self.accepting  # read before the declaration: one ending in between shows its run
        with db.connect(self.profile, "reader") as conn:
            row = records.paper_start_of(conn, operation)
        # A declaration acknowledges acceptance, not successful Docker startup.
        return {"run": {"paper_id": row["paper_id"], "candidate": row["config"].get("candidate"),
                        **{key: row["config"].get(key) for key in ("leverage", "scope")},
                        "symbols": row["symbols"], "state": "accepted", "write_status": "replayed"} if row else None,
                "starting": starting and row is None}

    def stop(self, paper_id: int) -> dict:
        with self.lock:
            asking = self.asking.setdefault(paper_id, threading.Lock())
        with asking:
            if paper_id in self.stopping:  # a duplicate, acknowledged once the first final intent is durable
                return {"paper_id": paper_id, "state": "stopping"}
            if (asked := self.cli("stop", "--paper-id", str(paper_id), "--request-only")).get("state") == "sealed":
                return asked
            self.stopping.add(paper_id)

        def run() -> None:
            try:
                self.cli("stop", "--paper-id", str(paper_id))
            except Failure as exc:
                print(f"paper stop {paper_id}: {exc.body}", file=sys.stderr, flush=True)
            finally:
                with self.lock:
                    self.stopping.discard(paper_id)
                self.listed = None

        threading.Thread(target=run, daemon=True).start()
        return {"paper_id": paper_id, "state": "stopping"}

    def delete(self, paper_id: int) -> dict:
        """Delete a sealed run (`paper delete`); the page asks the user first."""
        with self.lock:
            if paper_id in self.stopping:
                raise Failure(409, "PAPER_RUN_ACTIVE", f"paper run {paper_id} is being stopped")
        found = self.cli("delete", "--paper-id", str(paper_id))
        for caller in (self.requested, self.parity):
            self.comparisons.forget(caller.place(paper_id))
        self.journals.pop(paper_id, None)
        return found

    def resume_run(self, paper_id: int) -> dict:
        """Retry the existing checkpoint protocol; never start a replacement account."""
        found = self.cli("resume", "--paper-id", str(paper_id), *self.market_args())
        self.recovery_failures.pop(paper_id, None)
        return found

    def market_args(self) -> list[str]:
        """`--market` for a command that reads market terms (resume), as the daemon was configured."""
        return ["--market", self.market] if self.market else []

    def logs(self, paper_id: int, source: str, tail: int) -> dict:
        """Bounded plain text from this run's native container or sealed originals."""
        if source not in ("runner", "egress") or not 1 <= tail <= 2000:
            raise Failure(400, "USAGE_ERROR", "logs source is runner or egress; tail is 1..2000")
        with db.connect(self.profile, "reader") as conn:
            records.read_paper_run(conn, paper_id)
            sealed = records.seal_of(conn, paper_id)
        if sealed:
            data = self.files(paper_id, f"{source}.log").get(f"{source}.log", b"")
        else:
            named = runs.names(self.profile, paper_id)[source]
            result = runs._docker("logs", "--tail", str(tail), named)
            if result.returncode:
                raise Failure(503, "PAPER_UNAVAILABLE", "the run's container logs are unavailable")
            data = result.stdout + result.stderr
        text = b"\n".join(data.splitlines()[-tail:])[-262144:].decode("utf-8", errors="replace")
        return {"paper_id": paper_id, "source": source, "text": text, "sealed": bool(sealed)}

    def seal_ended(self) -> None:
        while True:
            time.sleep(SEAL_SECONDS)
            try:
                self.seal_found()
            except Exception as exc:  # the next pass tries again
                print(f"paper sealing: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    def clear_checks(self) -> None:
        """Once, when this daemon is the routed one and so the only one that runs: remove the recovery checks an earlier
        one was killed in (#6902), their directories and containers as listed then, before a start here has its own."""
        left, said = None, None
        while True:
            try:
                if self.active():
                    if left is None:
                        left = runs.recovery_checks()
                        for scratch in Path(tempfile.gettempdir()).glob(f"{preparation.SCRATCH}*/"):
                            shutil.rmtree(scratch, ignore_errors=True)
                    if left:
                        runs._checked("rm", "--force", *left)
                    return
            except Refusal as exc:
                if str(exc) != said:
                    print(f"paper recovery checks left: {exc}", file=sys.stderr, flush=True)
                said = str(exc)
            time.sleep(CLEAR_SECONDS)

    def keep_egress(self) -> None:
        """Its own thread: a run without its proxy gets no data, and a seal takes minutes."""
        said: dict[int, str] = {}
        while True:
            time.sleep(SEAL_SECONDS)
            try:
                found = runs.restart_egress(self.profile) if self.active() else {}
                for paper_id, how in found.items():
                    if said.get(paper_id) != how:  # one that stops or fails every time is said once
                        print(f"paper run {paper_id}: its egress proxy had stopped: {how}", file=sys.stderr, flush=True)
                said = found
            except Exception as exc:  # the next pass tries again
                print(f"paper egress: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    def seal_found(self) -> None:
        """Seal every end but a pause. An interruption continues the same unsealed run, or remains stopped.

        A missing/inconsistent recovery point never falls back to a fresh Sandbox account. The CLI serializes
        resume/stop/seal and counts actual attempts, including failures before journalling."""
        if not self.active():
            return
        found = self.runs()
        now = time.time()
        for run in found["runs"]:
            output = runs.run_dir(self.profile, run["paper_id"]) / "out"
            if run["state"] == "sealed" and (run.get("containers") or output.parent.exists()):
                self.recover(run["paper_id"], "seal")  # sealing a sealed run removes what it left: a failed removal, a directory
                continue
            if run["state"] == "running":
                self.parity.check(run)
            if run["state"] == "running" and (output / "STOP").exists() and run["paper_id"] not in self.stopping:
                try:
                    self.stop(run["paper_id"])
                except Failure as exc:
                    print(f"paper stop {run['paper_id']}: {exc.body}", file=sys.stderr, flush=True)
                continue
            orphan = orphaned(run, now)
            if (run["state"] != "ended" and not orphan) or run["paper_id"] in self.stopping:
                continue
            # An orphan has no runner container, which `resume` needs (#4163).
            action = "resume" if not orphan and runs.resumable(self.profile, run["paper_id"]) else "seal"
            self.recover(run["paper_id"], action, *(self.market_args() if action == "resume" else []))

    def recover(self, paper_id: int, action: str, *extra: str) -> None:
        """Run `action` (seal or resume) on a run, printing its failure once per run until it changes or succeeds."""
        try:
            self.cli(action, "--paper-id", str(paper_id), *extra)
            self.recovery_failures.pop(paper_id, None)
        except Failure as exc:
            if self.recovery_failures.get(paper_id) != exc.body:
                print(f"paper {action} {paper_id}: {exc.body}", file=sys.stderr, flush=True)
            self.recovery_failures[paper_id] = exc.body

    def keep_months(self) -> None:
        """Its own thread: reading Binance takes a minute for a whole pool, and no interrupted run waits for it."""
        while True:
            time.sleep(MONTHS_SECONDS)
            try:
                for run in self.runs()["runs"] if self.active() else []:
                    if run["state"] == "running":
                        self.write_months(run)
            except Exception as exc:  # the next pass tries again
                print(f"paper months: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    def write_months(self, run: dict) -> None:
        """Give a running run its next month's membership file once it is due (engine.membership): `paper months` in a
        child, for the controller never loads the market's readers (#4901)."""
        paper_id = run["paper_id"]
        try:
            now_ns = time.time_ns()
            due = month_due(runs.run_dir(self.profile, paper_id) / "inputs", f"{run['created_at']:%Y-%m}", now_ns)
            if due and self.month_tries.may(paper_id, due, now_ns, time.monotonic()):
                self.cli("months", "--paper-id", str(paper_id))
                self.month_failures.pop(paper_id, None)
        except (Failure, Refusal, OSError) as exc:
            message = f"paper months {paper_id}: {exc.body if isinstance(exc, Failure) else exc}"
            if self.month_failures.get(run["paper_id"]) != message:
                print(message, file=sys.stderr, flush=True)
            self.month_failures[run["paper_id"]] = message

    # Reads

    def last_config(self, candidate: str) -> dict | None:
        """preparation.defaults, read by `paper defaults` in a child (the market's readers stay out of the controller)."""
        return self.cli("defaults", "--candidate", candidate, "--research-ledger", self.research, *self.market_args(),
                        timeout=DEFAULTS_SECONDS, paper=False)["last"]

    def journal(self, paper_id: int) -> Journal:
        journal = self.journals.setdefault(paper_id, Journal())
        journal.read(runs.run_dir(self.profile, paper_id) / "out" / "events.jsonl")
        return journal

    def runs(self) -> dict:
        with self.reading:  # one reader at a time moves the journals' offsets
            if self.listed and time.monotonic() - self.listed[0] < LIST_SECONDS:
                return self.listed[1]
            return self._runs()

    def _runs(self) -> dict:
        found = runs.listing(self.profile)  # one ledger read: a run deleted meanwhile is still this listing's
        for run in found["runs"]:
            recovery = self.recovery_failures.get(run["paper_id"])
            if recovery and run["state"] in ("ended", "unsealed"):
                run["recovery"] = recovery
            if run["paper_id"] in self.stopping and run["state"] in ("running", "ended"):
                run["state"] = "stopping"
            if run["state"] == "sealed":
                self.journals.pop(run["paper_id"], None)
            else:
                journal = self.journal(run["paper_id"])
                run["readings"] = readings(run, journal)
                directory = runs.run_dir(self.profile, run["paper_id"]) / "out"
                run["readings"]["held"] = held(directory)
                # How often the strategy raised so far; the runner rewrites the file at each power of two.
                run["readings"]["exceptions"] = sum(item["count"] for item in read_failures(directory / FAILURES))
                # Whether an interruption can resume it: the runner's own verdict on its `started` line
                # (engine.recovery.declares_recovery); None before that line.
                run["recovery_declared"] = journal.reading.recovery_declared
                # Held after an interruption, and its positions without a working stop (user 2026-11-17: keep it
                # held, notify at once): derived from the journal, not stored.
                run["held_since"], run["unprotected"] = journal.reading.held_since, journal.unprotected()
                run["parity"] = parity.shown(self.parity.of(run["paper_id"]))
        found["starting"], found["sending"] = sorted(self.starting), list(self.sending.values())
        # What another computer's start on this one needs to know (paper.remote_start.listing).
        found["start"] = {"format": remote_start.FORMAT, "runtime": self.runtime, "version": product_version()}
        self.listed = (time.monotonic(), found)
        return found

    def files(self, paper_id: int, *wanted: str) -> dict[str, bytes]:
        with db.connect(self.profile, "reader") as conn:
            return records.paper_files(conn, paper_id, *wanted)


def orphaned(run: dict, now: float) -> bool:
    """Whether a declared run with no containers started more than ORPHAN_SECONDS before `now` (epoch seconds). The
    ledger stamps `created_at` with UTC_TIMESTAMP into a DATETIME, read back naive: it is UTC whatever the host's
    zone (doctor 20261108-02)."""
    if run["state"] != "unsealed":
        return False
    created = run["created_at"]
    return now - (created if created.tzinfo else created.replace(tzinfo=UTC)).timestamp() > ORPHAN_SECONDS


def handler(daemon: Daemon, hosts: frozenset[str]) -> type[BaseHTTPRequestHandler]:
    class Handler(Stream):
        controller = daemon
        protocol_version = "HTTP/1.1"

        def json(self, status: int, value) -> None:
            send_json(self, status, encode(value))

        def refuse(self, failure: Failure) -> None:
            self.close_connection = True
            self.refusal = failure.body
            self.json(failure.status, failure.body)

        def admitted(self) -> bool:
            if not trusted(self, hosts, ("cross-site", "same-site")):
                self.refuse(Failure(403, "FORBIDDEN", "requests come from the trade IDE's own page"))
                return False
            return True

        def do_GET(self) -> None:
            if not self.admitted():
                return
            url = urlsplit(self.path)
            query = {name: values[0] for name, values in parse_qs(url.query).items() if values}
            try:
                body_length(self)
                if url.path == f"{PREFIX}/health":
                    self.json(200, {"ledger": daemon.profile.database, "memory_budget": daemon.runs()["memory"]["room"],
                                    "runtime": daemon.runtime if isinstance(daemon.runtime, str) else None, "active": bool(daemon.active())})
                elif url.path == f"{PREFIX}/runs":
                    self.json(200, listing(daemon.runs()))
                elif url.path == f"{PREFIX}/defaults":
                    # a page start passes no --leverage, so the run takes the account defaults named here
                    self.json(200, {"last": daemon.last_config(query.get("candidate", "")),
                                    "account": {"starting_balance_usdt": ACCOUNT_CONTRACT["starting_balance_usdt"],
                                                "leverage": ACCOUNT_CONTRACT["default_leverage"]}})
                elif (other := REMOTE_START.fullmatch(url.path)) and other[2] == "starts":
                    self.json(200, daemon.remote_start_result(other[1], query.get("op_id", "")))
                elif url.path == f"{PREFIX}/starts":
                    self.json(200, daemon.start_result(query.get("op_id", "")))
                elif (found := STREAM.fullmatch(url.path)) and found[2] in ("stream", "part"):
                    symbol = query.get("symbol")
                    if symbol is not None and not SYMBOL.fullmatch(symbol):
                        raise Failure(400, "USAGE_ERROR", "symbol is a Binance symbol such as BTCUSDT")
                    at, since = (Cursor.read(query.get(name, "")) for name in ("at", "bars_at"))
                    if found[2] == "part":
                        equity = query.get("equity", "0")
                        self.json(200, self.part_of(int(found[1]), instrument_id(symbol) if symbol else None, since, at,
                                                    int(equity) if equity.isdecimal() else 0))
                    else:
                        self.stream(int(found[1]), instrument_id(symbol) if symbol else None, since, at)
                elif found and found[2] == "compare":
                    self.json(200, daemon.requested.compared(int(found[1])))
                elif other := REMOTE_COMPARE.fullmatch(url.path):
                    self.json(200, daemon.requested.compared(int(other[2]), other[1]))
                elif read := RECORDS.fullmatch(url.path):
                    from paper import remote as remote_records
                    self.json(200, remote_records.listing(daemon.profile, int(read[1])) if read[2] is None
                              else remote_records.chunk(daemon.profile, int(read[1]), int(read[2]), int(read[3])))
                elif found and found[2] == "logs":
                    try:
                        tail = int(query.get("tail", "200"))
                    except ValueError:
                        raise Failure(400, "USAGE_ERROR", "logs tail is an integer") from None
                    self.json(200, daemon.logs(int(found[1]), query.get("source", "runner"), tail))
                else:
                    raise Failure(404, "NOT_FOUND", url.path)
            except ValueError as exc:
                self.refuse(Failure(400, "USAGE_ERROR", str(exc)))
            except Failure as exc:
                self.refuse(exc)
            except Refusal as exc:
                self.refuse(Failure.refused(exc.as_dict()))

        def do_POST(self) -> None:
            if not self.admitted():
                return
            try:
                if not daemon.active():
                    raise Failure(503, "PAPER_UPGRADING", "the controller is a read-only release candidate")
                length = body_length(self)
                limit = MATERIAL_BODY if self.path == f"{PREFIX}/runs" else BODY_LIMIT
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    raise Failure(415, "USAGE_ERROR", "a POST carries a JSON body")
                if length > limit:
                    raise Failure(413, "USAGE_ERROR", f"this POST's body is at most {limit // 1024} KiB")
                body = json.loads(self.rfile.read(length) or b"{}")
                found = STREAM.fullmatch(urlsplit(self.path).path)
                if self.path == f"{PREFIX}/runs":  # a body that is no object names no candidate
                    self.json(200, daemon.start(body if isinstance(body, dict) else {}))
                elif (other := REMOTE_START.fullmatch(self.path)) and other[2] == "runs":
                    if isinstance(body, dict) and "prepared" in body:
                        raise Failure(400, "USAGE_ERROR", "a start on a remote machine is prepared here")
                    self.json(200, daemon.start(body if isinstance(body, dict) else {}, other[1]))
                elif found and found[2] == "stop":
                    self.json(200 if (stopped := daemon.stop(int(found[1])))["state"] == "sealed" else 202, stopped)
                elif found and found[2] == "resume":
                    self.json(200, daemon.resume_run(int(found[1])))
                elif found and found[2] == "compare":
                    if not isinstance(body, dict) or not isinstance(body.get("preliminary", False), bool):
                        raise Failure(400, "USAGE_ERROR", 'a comparison\'s body is {} or {"preliminary": true}')
                    self.json(202, daemon.requested.compare(int(found[1]), body.get("preliminary", False)))
                elif found and found[2] == "delete":
                    self.json(200, daemon.delete(int(found[1])))
                elif other := REMOTE_COMPARE.fullmatch(urlsplit(self.path).path):
                    if body not in ({}, None):
                        raise Failure(400, "USAGE_ERROR", "a remote run's comparison's body is {}")
                    self.json(202, daemon.requested.compare(int(other[2]), machine=other[1]))
                elif self.path == f"{PREFIX}/machines":
                    self.json(200, daemon.machines.propose(body if isinstance(body, dict) else {}))
                elif named := MACHINE.fullmatch(self.path):
                    act = daemon.machines.confirm if named[2] == "confirm" else daemon.machines.remove
                    self.json(200, act(named[1], body if isinstance(body, dict) else {}))
                else:
                    raise Failure(404, "NOT_FOUND", self.path)
            except ValueError:
                self.refuse(Failure(400, "USAGE_ERROR", "the content length or the JSON body is malformed"))
            except Failure as exc:
                self.refuse(exc)
            except Refusal as exc:
                self.refuse(Failure.refused(exc.as_dict()))

        def log_request(self, code="-", size="-") -> None:
            # The page polls; only a failed request is news, logged with the refusal's code and message.
            if int(code) >= 400:
                said = getattr(self, "refusal", None) or {}
                reason = f'{said.get("code", "")}: {said.get("message", "")}'[:300] if said else size
                self.log_message('"%s" %s %s', self.requestline, code, reason)

        def log_message(self, format: str, *args) -> None:
            sys.stderr.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {format % args}\n")

    return Handler


def shared_tmpdir() -> None:
    """In a container, the run and replay containers it starts are created by the host's Docker, which
    mounts their inputs (a comparison's market export among them) by host path; so the temporary
    directory must be a host directory mounted at its own path, named by TMPDIR. Python falls back to
    /tmp, a path only the container has, when TMPDIR is unset or unusable, so that is refused here."""
    given = os.environ.get("TMPDIR")
    if not given or not os.path.isdir(given) or not os.access(given, os.W_OK | os.X_OK):
        raise refuse("USAGE_ERROR", "in a container the paper daemon needs TMPDIR: a writable host directory mounted "
                                    "at its own path", missing=("TMPDIR",))
    if Path(tempfile.gettempdir()).resolve() != Path(given).resolve():
        raise refuse("USAGE_ERROR", f"the temporary directory is {tempfile.gettempdir()}, not TMPDIR {given}",
                     missing=("TMPDIR",))


def serve(ledger: str | None, market: str | None, host: str, port: int, hosts: list[str], product: Path,
          runtime: str | None = None, research: str | None = None,
          release_route: Path | None = None, release_name: str | None = None, remote: Path | None = None) -> None:
    inside = CONTAINER_MARK.exists()
    if host not in LOOPBACK and not inside:
        raise refuse("USAGE_ERROR", "the paper daemon listens on loopback only, except inside a container")
    if inside:
        shared_tmpdir()
        leftovers.clear("TRADE_EXPORTS")  # registration.inputs
    daemon = Daemon(ledger, market, product, runtime, research, release_route, release_name, remote)
    allowed = frozenset(hosts or [f"127.0.0.1:{port}", f"localhost:{port}", f"host.docker.internal:{port}"])
    server = Server((host, port), handler(daemon, allowed))
    threading.Thread(target=daemon.seal_ended, daemon=True).start()
    threading.Thread(target=daemon.keep_egress, daemon=True).start()
    threading.Thread(target=daemon.keep_months, daemon=True).start()
    if inside:
        threading.Thread(target=daemon.clear_checks, daemon=True).start()
    threading.Thread(target=sweep, args=(daemon.requested.root,), daemon=True).start()
    print(f"paper runs of {daemon.profile.database} at http://{host}:{port}{PREFIX}/", file=sys.stderr, flush=True)
    server.serve_forever()
