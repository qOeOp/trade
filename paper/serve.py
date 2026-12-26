"""The paper daemon (`paper serve`): one Paper database's runs over HTTP, for the trade IDE's Paper panel.
Candidates and their last research replay are read on the research ledger (default: the active one). The market is
read only by command line children (`paper defaults`, `paper months`), so this long-lived process holds no market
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

from array import array
import base64
from bisect import bisect_left
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from datetime import UTC
import gzip
from http.server import BaseHTTPRequestHandler
from itertools import chain
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import parse_qs, urlsplit

from deploy.release_host import printed_refusal
from engine.config import ACCOUNT_CONTRACT, SYMBOL, instrument_id
from ledger import db, paper as records
from crosscheck import run_journal
from shared.exec_ssh import MATERIAL_BODY, SECONDS as SSH_SECONDS, Remote, RemoteRefusal, names as machine_names, send as send_over_ssh
from shared.http import Server, body_length, encode, send_json, trusted
from shared.errors import Refusal
from shared.failures import FAILURES, failure_records, read_failures
from shared import profiles
from shared.refusals import refuse
from shared.version import product_version
from paper import machines, parity, remote_start, runs
from paper.comparisons import Failure, Keeper, Requested
from paper.journal import START, Cursor, Journal, NotThePage, bars_between, batch, readings, sealed_chunks, sent_chunks


PREFIX = "/api/paper"
BODY_LIMIT = 64 * 1024  # but a start another computer prepared carries its source: shared.exec_ssh.MATERIAL_BODY
PART_BYTES = 4 * 1024 * 1024  # of a run's stream in one answer (Part), before compression: below shared.exec_ssh.MAX_ANSWER
EQUITY_POINTS = 100_000  # of an equity path in one part: a minute each
EQUITY_AGAIN = 60  # the last points of an equity path a part sends again: a late funding settlement can change them
LIST_SECONDS = 2.0  # how long a runs listing is reused
SEAL_SECONDS = 15.0  # between looks for runs that ended on their own
ORPHAN_SECONDS = 600  # a declared run with no containers this long after its start is sealed
STREAM_SECONDS = 1.0
# Sealed runs (a chain's earlier ones) whose readings a controller keeps: later streams parse only what they send
SEALED_KEPT = 8  # #4910
HEARTBEAT_SECONDS = 15.0
CLI_SECONDS = 900
REMOTE_START_SECONDS = CLI_SECONDS + SSH_SECONDS  # a start prepared here, then sent
DEFAULTS_SECONDS = 60  # an uncalibrated example value: a page's start form waits on it
# Between `paper months` of the same months due while the latest market day does not hold them yet (the followed
# metrics behind the bars): how much later a month file can come than the market day that holds it
MONTHS_SECONDS = 60
REMOTE_MONTHS_SECONDS = 1800  # between looks at the remote machines' runs for a month they lack
LOOPBACK = ("127.0.0.1", "::1", "localhost")
# Docker writes this file into every container: there the daemon may listen beyond loopback.
CONTAINER_MARK = Path("/.dockerenv")
START_ID = re.compile(r"paper-web:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
STREAM = re.compile(rf"{PREFIX}/runs/(\d+)/(stream|part|stop|resume|logs|compare|delete|months)\Z")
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


def equity_tail(sent: list | None, readings: dict) -> dict:
    """The `readings` event of a stream that already sent the equity path `sent` (None: nothing yet): the points
    from the first that differs (`equity_from`), since the path only grows by a minute at a time; a funding
    settlement journalled after its minute's snapshot can still change the last ones."""
    path, start = readings["equity"], 0
    for before, now in zip(sent or (), path, strict=False):
        if before != now:
            break
        start += 1
    return readings | {"equity": path[start:], "equity_from": start}


def _changed(live: dict) -> tuple:
    return len(live["equity"]), live["last_bar_ns"], live["fills"], live["orders_submitted"], live["exceptions"], live.get("input_start_ns")


class Full(Exception):
    """A part holds as much of a run's stream as one answer carries; the next one goes on from its last cursor."""


class Unnamed(Exception):
    """A part outgrew one answer before any cursor the next one could go on from."""


class Part:
    """A run's stream answered a part at a time, for a page that reads the run over SSH, where nothing streams
    (ide/research_graph/exec_remote.py): the events the stream would send from the page's cursors on, up to PART_BYTES."""

    def __init__(self, equity: int):
        self.equity, self.events, self.size, self.named, self.more = equity, list[list](), 0, False, False

    def add(self, kind: str, value, at: Cursor | None) -> None:
        data = json.dumps(value, default=str)
        self.events.append([kind, str(at) if at else None, data])
        self.size += len(data)
        if at and self.size >= PART_BYTES:
            self.more = True
            raise Full
        self.named = self.named or at is not None
        if self.size >= 3 * PART_BYTES and not self.named:
            raise Unnamed

    def answer(self) -> dict:
        data = gzip.compress(json.dumps(self.events).encode(), 6, mtime=0)
        return {"events": base64.b64encode(data).decode(), "more": self.more}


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
        self.month_tries: dict[int, tuple[list[str], float]] = {}  # a run's months due at its last `paper months`, and when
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
                return self.cli(*argv)
            try:
                return self.cli(*argv, paper=False, timeout=REMOTE_START_SECONDS)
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

    def take_months(self, paper_id: int, body: dict) -> dict:
        """The month files another computer sends a run it prepared (paper.remote_start.take_months)."""
        self.require_execution()
        with self.given(body.get("months")) as path:
            return self.cli("months", "--paper-id", str(paper_id), "--prepared", path)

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
                self.write_months(run)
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

    def write_months(self, run: dict) -> None:
        """Give a running run each new month's membership file once the market holds that month: `paper months` in a
        child once the market directory has a month the run lacks (runs.months_due), again after MONTHS_SECONDS while
        the latest market day does not hold it yet. The controller never loads the market's readers (#4901)."""
        paper_id = run["paper_id"]
        try:
            due = runs.months_due(profiles.market(self.market), runs.run_dir(self.profile, paper_id),
                                  f"{run['created_at']:%Y-%m}")
            tried = self.month_tries.get(paper_id)
            if due and (tried is None or tried[0] != due or time.monotonic() - tried[1] >= MONTHS_SECONDS):
                self.month_tries[paper_id] = (due, time.monotonic())
                self.cli("months", "--paper-id", str(paper_id), *self.market_args())
            self.month_failures.pop(paper_id, None)
        except (Failure, Refusal, OSError) as exc:
            message = f"paper months {paper_id}: {exc.body if isinstance(exc, Failure) else exc}"
            if self.month_failures.get(run["paper_id"]) != message:
                print(message, file=sys.stderr, flush=True)
            self.month_failures[run["paper_id"]] = message

    def send_months(self) -> None:
        said: dict[str, str] = {}
        while True:
            time.sleep(REMOTE_MONTHS_SECONDS)
            self.send_months_once(said)

    def send_months_once(self, said: dict[str, str]) -> None:
        """Give the runs prepared here on every remote machine their next months' files, as write_months does here: a
        child for a machine once the market directory has a month a run there lacks. In a thread of its own: a machine
        may take long to answer, or not at all. `said`: each machine's last failure, printed once."""
        for name in machine_names(self.remote) if self.active() else []:
            try:
                machine = Remote.load(self.remote, name)
                status, found = send_over_ssh(machine, "GET", f"{PREFIX}/runs", None, seconds=60)
                held = runs.held_months(profiles.market(self.market))
                if status == 200 and any(run.get("state") == "running" and isinstance(run.get("months"), list)
                                         and any(month > max([str(run["created_at"])[:7], *run["months"]]) for month in held)
                                         for run in found["runs"]):
                    self.cli("months", "--remote", str(machine.key.parent), *self.market_args(), paper=False)
                said.pop(name, None)
            except Exception as exc:  # a machine's answer may be anything: the other machines' months go on
                message = f"paper months on {name}: {exc.body if isinstance(exc, Failure) else repr(exc)}"
                if said.get(name) != message:
                    print(message, file=sys.stderr, flush=True)
                said[name] = message

    # Reads

    def last_config(self, candidate: str) -> dict | None:
        """runs.defaults, read by `paper defaults` in a child (the market's readers stay out of the controller)."""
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
                # (engine.paper_session.declares_recovery); None before that line.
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
    class Handler(BaseHTTPRequestHandler):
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
                if not (self.headers.get("Content-Type") or "").startswith("application/json") or length > limit:
                    raise Failure(415, "USAGE_ERROR", "a POST carries a JSON body of at most 64 KiB")
                body = json.loads(self.rfile.read(length) or b"{}")
                found = STREAM.fullmatch(urlsplit(self.path).path)
                if self.path == f"{PREFIX}/runs":  # a body that is no object names no candidate
                    self.json(200, daemon.start(body if isinstance(body, dict) else {}))
                elif (other := REMOTE_START.fullmatch(self.path)) and other[2] == "runs":
                    if isinstance(body, dict) and "prepared" in body:
                        raise Failure(400, "USAGE_ERROR", "a start on a remote machine is prepared here")
                    self.json(200, daemon.start(body if isinstance(body, dict) else {}, other[1]))
                elif found and found[2] == "months":
                    self.json(200, daemon.take_months(int(found[1]), body if isinstance(body, dict) else {}))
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

        part: Part | None = None  # in place of a stream (part_of)

        def send_event(self, kind: str, value, at: Cursor | None = None) -> None:
            if self.part is not None:
                self.part.add(kind, value, at)
                return
            named = f"id: {at}\n" if at else ""
            self.wfile.write(f"{named}event: {kind}\ndata: {json.dumps(value, default=str)}\n\n".encode())
            self.wfile.flush()

        def send_batch(self, at: Cursor | None, kept: list[dict], found: dict[str, list[list]]) -> None:
            """`lines` and, for the Account view, `closes`; the last of them names the cursor reached, once both are sent."""
            self.send_event("lines", kept, None if found else at)
            if found:
                self.send_event("closes", found, at)

        def send_parts(self, at: Cursor, chunks: Iterable[tuple[Cursor | None, list[dict]]], instrument: str | None) -> Cursor:
            """What the page lacks, a STREAM_SECONDS' read of `chunks` at a time (#4609), a read ending at the first part
            written after the page has gone (#4659), then `loaded`; the cursor reached, `at` with nothing after it. A part
            that ends before `at` names none: the page keeps it only once the rest is there."""
            kept, found, since = list[dict](), dict[str, list[list]](), time.monotonic()
            reached: Cursor | None = None
            for reached, chunk in chunks:
                more, closes = batch(chunk, instrument)
                kept += more
                for symbol, pairs in closes.items():
                    found.setdefault(symbol, []).extend(pairs)
                if self.part is not None or time.monotonic() - since >= STREAM_SECONDS:
                    self.send_batch(reached, kept, found)
                    kept, found, since = [], {}, time.monotonic()
            self.send_batch(reached or at, kept, found)
            self.send_event("loaded", {})
            return reached or at

        def first(self, path: Path, paper_id: int, instrument: str | None, since: Cursor, at: Cursor) -> Cursor:
            """Send a running run's first batch: from the page's cursors when they are of this journal, else whole."""
            if at.stands(path):
                self.send_event("resumed", True)
            else:
                if at != START and not path.exists():
                    raise FileNotFoundError(path)  # sealed and removed meanwhile: the page asks again
                since = at = START
            offsets = array("q")
            if instrument and since != at:
                with daemon.reading:  # one reader at a time moves the journals' offsets
                    journal = daemon.journal(paper_id)
                    if journal.offset < at.offset:
                        raise FileNotFoundError(path)  # sealed and removed meanwhile: the page asks again
                    found = journal.bars_at.get(instrument, offsets)
                    offsets = found[bisect_left(found, since.offset):bisect_left(found, at.offset)]
            earlier = ((None, bars) for bars in bars_between(path, since, at, instrument, offsets))
            return self.send_parts(at, chain(earlier, sent_chunks(path, at, instrument)), instrument)

        def sealed(self, row: dict, instrument: str | None, files: dict[str, bytes], seal: dict, since: Cursor,
                   at: Cursor) -> None:
            """A sealed run's stream from its capture, decompressed and parsed a block at a time, never whole (#4614): what
            the page lacks (whole when its cursors are of another journal, which only reading up to them tells), its failures
            and readings, then the end."""
            key = (row["paper_id"], seal.get("stopped_ns"))
            known = daemon.sealed_readings.get(key)
            for bars_from, start in ((since, at), (START, START)):
                journal = Journal()
                if start != START:
                    self.send_event("resumed", True)
                try:
                    self.send_parts(start, sealed_chunks(run_journal.sealed_blocks(files), bars_from, start, instrument,
                                                         None if known else journal), instrument)
                    break
                except NotThePage:
                    self.send_event("resumed", False)
            failures = failure_records(files.get(FAILURES))
            self.send_event("failures", failures)
            if not known:  # a few runs' readings are kept (#4910); a run sealed before #5332 has its E in rows no reader takes
                known = readings(row, journal, seal.get("stopped_ns")) | {
                    "exceptions": sum(item["count"] for item in failures),
                    "late_bars": seal.get("late_bars", journal.reading.closes.late)}
                daemon.sealed_readings = dict([*list(daemon.sealed_readings.items())[-(SEALED_KEPT - 1):], (key, known)])
            self.send_readings(None, known)
            if self.part is not None and self.part.more:
                raise Full  # the rest of the equity path comes before the end
            self.send_event("end", seal)

        def part_of(self, paper_id: int, instrument: str | None, since: Cursor, at: Cursor, equity: int) -> dict:
            """What stream() would send now from these cursors on, up to one answer (Part), its readings with the equity
            path's points from the `equity` the page holds; `more` when the rest does not wait for the run."""
            found = self.recorded(paper_id)
            self.part = Part(equity)
            try:
                try:
                    self.events(*found, instrument, since, at)
                except Unnamed:  # the bars the page lacks before its cursor pass an answer: the run whole, in parts
                    self.part = Part(0)
                    self.send_event("resumed", False)
                    self.events(*found, instrument, START, START)
            except Full:
                pass
            except FileNotFoundError:  # sealed and removed meanwhile: the page asks again
                self.part = Part(equity)
            answer, self.part = self.part.answer(), None
            return answer

        def stream(self, paper_id: int, instrument: str | None, since: Cursor, at: Cursor) -> None:
            """Server-sent events: `resumed` (when the journal is the one of the page's cursors: the stream sends the bars
            after `since` and the other lines after `at`; without it, or said to be false, the whole journal follows and
            the page drops what it holds), `lines` (that, in parts, then what is appended: every line but the bars of
            other contracts), `closes` (for a stream of no contract, the Account view's: every contract's bar closes
            (batch())), `loaded` (once the first `lines` and `closes`, in one part or several, are sent), `state`
            (state.json as it is replaced), `failures` (the strategy's runtime failure records as the runner rewrites
            them, or the sealed capture's), `readings` (readings(), as they change, with the equity path's new points
            only: equity_tail()) and `end` (the seal) once the run is sealed. An event's id is the cursor reached: the
            page names it in the URL of its next stream (a Last-Event-ID, which a proxy may drop, is not read)."""
            found = self.recorded(paper_id)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.events(*found, instrument, since, at)
            except OSError:
                pass  # the page went away
            except Refusal:
                # The ledger refused a read once the stream had begun: the stream ends rather than carry a
                # second response, and the page's reconnect hears why (its 409, above).
                pass
            finally:
                self.close_connection = True

        def recorded(self, paper_id: int) -> tuple[dict, dict | None, dict[str, bytes]]:
            """The run's declaration, its seal and, of a sealed one, the files a stream reads."""
            with db.connect(daemon.profile, "reader") as conn:
                row = records.read_paper_run(conn, paper_id)
                sealed = records.seal_of(conn, paper_id)
            return row, sealed, daemon.files(paper_id, "events/", FAILURES) if sealed else {}

        def send_readings(self, sent: list | None, current: dict) -> None:
            if self.part is not None:  # the page says how many points it holds, and the last of them are sent again
                start = max(0, min(self.part.equity, len(current["equity"])) - EQUITY_AGAIN)
                path = current["equity"][start:start + EQUITY_POINTS]
                self.part.more = start + len(path) < len(current["equity"])
                self.send_event("readings", current | {"equity": path, "equity_from": start})
            else:
                self.send_event("readings", equity_tail(sent, current))

        def events(self, row: dict, sealed: dict | None, files: dict[str, bytes], instrument: str | None,
                   since: Cursor, at: Cursor) -> None:
            """What stream() describes, until the run is sealed; for a part (part_of), what there is now."""
            paper_id = row["paper_id"]
            if sealed is not None:
                self.sealed(row, instrument, files, sealed, since, at)
                return
            directory = runs.run_dir(daemon.profile, row["paper_id"]) / "out"
            at = self.first(directory / "events.jsonl", paper_id, instrument, since, at)
            state_seen, failures_seen, beat, shown = 0.0, 0.0, time.monotonic(), None
            path = None  # the equity path the stream sent: each readings event carries only what follows it
            while True:
                lines: list[dict] = []
                for reached, chunk in sent_chunks(directory / "events.jsonl", at, instrument):
                    at, lines = reached, lines + chunk
                kept, found = batch(lines, instrument)
                if kept or found:
                    self.send_batch(at, kept, found)
                    beat = time.monotonic()
                try:
                    modified = (directory / "state.json").stat().st_mtime
                    if modified != state_seen:
                        state_seen = modified
                        self.send_event("state", json.loads((directory / "state.json").read_text()))
                except (FileNotFoundError, ValueError):
                    pass
                try:
                    modified = (directory / FAILURES).stat().st_mtime
                    if modified != failures_seen:
                        failures_seen = modified
                        self.send_event("failures", read_failures(directory / FAILURES))
                except FileNotFoundError:
                    pass
                if time.monotonic() - beat > HEARTBEAT_SECONDS:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
                    beat = time.monotonic()
                listed = next((run for run in daemon.runs()["runs"] if run["paper_id"] == paper_id), None)
                if listed is not None and listed["state"] == "sealed":
                    # The run's directory may be gone before its last lines were read: they, its failures
                    # and readings come from the capture, then the end.
                    self.sealed(row, instrument, daemon.files(paper_id, "events/", FAILURES), listed["seal"], at, at)
                    return
                current = (listed or {}).get("readings")
                if current is not None and _changed(current) != shown:  # a new minute, bar or fill
                    shown = _changed(current)
                    self.send_readings(path, current)
                    path = current["equity"]
                if self.part is not None:
                    return
                time.sleep(STREAM_SECONDS)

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
    daemon = Daemon(ledger, market, product, runtime, research, release_route, release_name, remote)
    allowed = frozenset(hosts or [f"127.0.0.1:{port}", f"localhost:{port}", f"host.docker.internal:{port}"])
    server = Server((host, port), handler(daemon, allowed))
    threading.Thread(target=daemon.seal_ended, daemon=True).start()
    if remote is not None:
        threading.Thread(target=daemon.send_months, daemon=True).start()
    print(f"paper runs of {daemon.profile.database} at http://{host}:{port}{PREFIX}/", file=sys.stderr, flush=True)
    server.serve_forever()
