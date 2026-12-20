"""The paper daemon (`paper serve`): one Paper database's runs over HTTP, for the trade IDE's Paper panel.
Candidates and their last research replay are read on the research ledger (default: the active one). The market is
read only by command line children (`paper defaults`, `paper months`), so this long-lived process holds no market
reader (pyarrow, numpy, pandas) and no Nautilus (#4901).

It listens on loopback only, or inside a container on the container's own address, which only the
compose network reaches (docs/plans/paper-compose-deployment.zh.md); the IDE service in front proxies
``/api/paper/`` to it and adds the page's
token (ide/research_graph/serve.py). Reads happen here: the runs with their readings so far, a
run's journal as it grows, a version's last research replay. Every write (start, stop, seal, delete) is the
command line ``python -m cli.main paper …`` run with an allowlisted environment, so the Paper database is
written only through it. Explicit ends are sealed. An interrupted runner resumes the same unsealed
run only from a verified native checkpoint; an unavailable recovery point remains stopped, with its
account and originals retained. A recovery never silently starts another account.

A comparison (`paper compare`) runs the command line in the background into the temporary
directory and is read back from there; it writes nothing to either database. Only a run's latest output is kept.

A request's Host must be an allowed one; a browser request from another origin is refused, and a POST
carries JSON, which a page elsewhere cannot send without a preflight this server never answers.
"""

from __future__ import annotations

from collections.abc import Iterable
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
from urllib.parse import parse_qs, urlsplit

from deploy.release_host import printed_refusal
from engine.config import ACCOUNT_CONTRACT, SYMBOL, instrument_id
from ledger import db, paper as records, server
from crosscheck import run_journal
from shared.http import Server, body_length, encode, send_json, trusted
from shared.errors import Refusal
from shared.failures import FAILURES, failure_records, read_failures
from shared import profiles
from shared.refusals import refuse
from paper import compare, memory, parity, runs
from paper.journal import (Journal, NotThePage, Resume, bars_from, batch, readings, resume_point, resumed, sent_chunks,
                           sealed_lines)
from runtime import container


PREFIX = "/api/paper"
BODY_LIMIT = 64 * 1024
LIST_SECONDS = 2.0  # how long a runs listing is reused
SEAL_SECONDS = 15.0  # between looks for runs that ended on their own
ORPHAN_SECONDS = 600  # a declared run with no containers this long after its start is sealed
STREAM_SECONDS = 1.0
# Sealed runs (a chain's earlier ones) whose readings a controller keeps: later streams parse only what they send
SEALED_KEPT = 8  # #4910
HEARTBEAT_SECONDS = 15.0
CLI_SECONDS = 900
DEFAULTS_SECONDS = 60  # an uncalibrated example value: a page's start form waits on it
# Between `paper months` of the same months due while the latest market day does not hold them yet (the followed
# metrics behind the bars): how much later a month file can come than the market day that holds it
MONTHS_SECONDS = 60
# What a command line child gets of this process's environment: the docker client's and the product's own.
CHILD_ENV = (*container.DOCKER_ENV, memory.BUDGET_ENV, "TRADE_LEDGER_HOME", "RESEARCH_DOLT_BINARY", "DOLT_ROOT_PATH", server.DOLT_HOST)
LOOPBACK = ("127.0.0.1", "::1", "localhost")
# Docker writes this file into every container: there the daemon may listen beyond loopback.
CONTAINER_MARK = Path("/.dockerenv")
START_ID = re.compile(r"paper-web:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
STREAM = re.compile(rf"{PREFIX}/runs/(\d+)/(stream|stop|resume|logs|compare|delete)\Z")
# The comparison here of a sealed run of the remote execution host (Daemon.compare, remote).
REMOTE_COMPARE = re.compile(rf"{PREFIX}/remote/runs/(\d+)/compare\Z")
# A sealed run's records, read back by a workstation that compares it (paper.remote).
RECORDS = re.compile(rf"{PREFIX}/runs/(\d+)/records(?:/(\d+)/(\d+))?\Z")


class Failure(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.body = status, {"code": code, "message": message}

    @classmethod
    def refused(cls, found: dict) -> Failure:
        """A product refusal (what a command prints: Refusal.as_dict() with its next_actions) as HTTP: the caller's mistake 400, a
        service it needs not answering (the ledger, Docker) 503, the command's own unreadable failure 500, any other
        refusal (the ledger's or the runs' state) 409. The body keeps what the refusal says it wrote and names."""
        code = found.get("code", "PAPER_FAILED")
        status = 400 if code == "USAGE_ERROR" \
            else 503 if code in ("LEDGER_UNAVAILABLE", "RUNTIME_UNAVAILABLE") else 500 if code == "PAPER_FAILED" else 409
        failure = cls(status, code, found.get("message", ""))
        failure.body |= {key: found[key] for key in ("missing", "write_status", "next_actions") if key in found}
        return failure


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


def unprotected(lines: list[dict], since: int | None) -> list[dict]:
    """The positions of a run held since `since` (paper.compare.held_since) that have no working protective stop: a
    `protection_gap` journalled after the held start (engine.paper_session journals one still open again then), with no
    later event closing that position. Derived from the journal, never stored. The holder places no order, so a
    position's stops only shrink while it is held; one whose quantity later fell within its remaining stops is still
    named here until it closes."""
    if since is None:
        return []
    found: dict[str, dict] = {}
    for line in lines:
        if (line.get("wall_ns") or 0) < since:
            continue
        key = line.get("position_id")
        if line["kind"] == "protection_gap" and key:
            found[key] = {"position_id": key, "instrument_id": line.get("instrument_id"), "since_ns": line.get("since_ns")}
        elif line["kind"] == "position" and key in found and (
                line.get("type") == "PositionClosed" or not run_journal.signed_quantity(line)):
            del found[key]
    return list(found.values())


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


def resume_of(query: dict[str, str]) -> Resume | None:
    """The stream's `lines`, `last` and `bars` parameters, all or none."""
    if not {"lines", "last", "bars"} & query.keys():
        return None
    try:
        found = Resume(int(query["lines"]), int(query["last"]), int(query["bars"]))
    except (KeyError, ValueError):
        raise Failure(400, "USAGE_ERROR", "a resumed stream names lines, last and bars, each an integer") from None
    if found.lines < 0:
        raise Failure(400, "USAGE_ERROR", "lines counts the journal lines the page holds")
    return found


class Daemon:
    def __init__(self, ledger: str | None, market: str | None, product: Path, runtime: str | None = None,
                 research: str | None = None, release_route: Path | None = None, release_name: str | None = None,
                 remote: Path | None = None):
        self.ledger, self.market, self.product, self.runtime = ledger, market, product, runtime
        self.remote = remote  # the remote execution host's registration directory (shared.exec_ssh), if any
        self.profile = db.profile(ledger, holds="paper")
        self.research_profile = db.profile(research)
        # How the start command names the research ledger: as given, else the active one's profile name.
        self.research = research or self.research_profile.name
        self.lock = threading.Lock()
        self.reading = threading.Lock()
        self.starting: set[str] = set()
        self.stopping: set[int] = set()
        self.asking: dict[int, threading.Lock] = {}  # a run's stop request, not the daemon's lock: its duplicates wait
        self.journals: dict[int, Journal] = {}
        self.listed: tuple[float, dict] | None = None
        self.comparing: dict[int | str, dict] = {}  # a remote run's under remote-<paper_id>
        self.sealed_readings: dict[tuple[int, object], dict] = {}
        self.parity = parity.Gate(self)  # Gate B: each running run compared with its replay on run days 1, 2, 4, 8, … (paper.parity.due)
        self.recovery_failures: dict[int, dict] = {}
        self.month_failures: dict[int, str] = {}
        self.month_tries: dict[int, tuple[list[str], float]] = {}  # a run's months due at its last `paper months`, and when
        self.release_route, self.release_name = release_route, release_name

    def active(self) -> bool:
        from paper.release import selected
        return selected(self.release_route, self.release_name)

    # Writes: the command line

    def cli(self, *argv: str, timeout: float = CLI_SECONDS, paper: bool = True) -> dict:
        command = [sys.executable, "-m", "cli.main", "paper", *argv, *(["--ledger", self.ledger] if self.ledger and paper else [])]
        env = {name: os.environ[name] for name in CHILD_ENV if name in os.environ}
        try:
            done = subprocess.run(command, cwd=self.product, capture_output=True, text=True, timeout=timeout,
                                  check=False, env=env)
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

    def start(self, body: dict) -> dict:
        candidate, symbols, universe, operation = (body.get(k) for k in ("candidate", "symbols", "universe", "op_id"))
        if operation is not None and (not isinstance(operation, str) or not START_ID.fullmatch(operation)):
            raise Failure(400, "USAGE_ERROR", "op_id is paper-web:<UUID v4>")
        if not isinstance(candidate, str) or not candidate:
            raise Failure(400, "USAGE_ERROR", "the body names a candidate")
        if universe not in (None, "pool") or (symbols is not None and (
                universe is not None or not isinstance(symbols, list) or not symbols
                or not all(isinstance(s, str) and SYMBOL.fullmatch(s) for s in symbols))):
            raise Failure(400, "USAGE_ERROR", "symbols are Binance symbols such as BTCUSDT, or universe is pool")
        with self.lock:
            if candidate in self.starting:
                raise Failure(409, "PAPER_RUN_ACTIVE", f"{candidate} is already starting")
            self.starting.add(candidate)
        try:
            scope = ["--universe", "pool"] if universe else ["--symbols", *symbols] if symbols else []
            runtime = ["--runtime", self.runtime] if self.runtime else []
            return self.cli("start", "--candidate", candidate, *scope, *self.market_args(), *runtime,
                            *(["--op-id", operation] if operation else []), "--research-ledger", self.research)
        finally:
            with self.lock:
                self.starting.discard(candidate)

    def start_result(self, operation: str) -> dict:
        if not START_ID.fullmatch(operation):
            raise Failure(400, "USAGE_ERROR", "op_id is paper-web:<UUID v4>")
        with db.connect(self.profile, "reader") as conn:
            row = records.paper_start_of(conn, operation)
        # A declaration acknowledges acceptance, not successful Docker startup.
        return {"run": {"paper_id": row["paper_id"], "candidate": row["config"].get("candidate"),
                        "symbols": row["symbols"], "state": "accepted", "write_status": "replayed"} if row else None}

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
        self.parity.forget(paper_id)  # first: a comparison ending from here on keeps nothing
        with self.lock:
            self.comparing.pop(paper_id, None)
        for path in self.compare_outputs(paper_id):
            shutil.rmtree(path, ignore_errors=True)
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

    def compare_root(self) -> Path:
        return parity.compare_root(runs.ledger_key(self.profile))

    def compare_outputs(self, paper_id: int) -> list[Path]:
        """A run's comparison outputs, oldest first. The temporary directory outlives this process."""
        return sorted(self.compare_root().glob(f"{paper_id}-*"))

    def compare(self, paper_id: int, preliminary: bool = False, remote: bool = False) -> dict:
        """Start `paper compare` of a sealed run in the background (`preliminary`: --preliminary, on Binance's REST
        where the market does not reach yet; `remote`: --remote, a sealed run of the registered remote execution
        host, read back over SSH, paper.remote); its result is read with compared()."""
        if remote:
            root = self.remote_root()
        else:
            with db.connect(self.profile, "reader") as conn:
                records.read_paper_run(conn, paper_id)
                if records.seal_of(conn, paper_id) is None:
                    raise Failure(409, "PAPER_RUN_ACTIVE", f"paper run {paper_id} is not sealed")
            root = self.compare_root()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)  # a failure here leaves no comparison marked as running
        key: int | str = f"{root.name}-{paper_id}" if remote else paper_id
        with self.lock:
            if (self.comparing.get(key) or {}).get("state") == "comparing":
                return {"paper_id": paper_id, "state": "comparing"}
            self.comparing[key] = {"state": "comparing", "started": time.time()}
        output = root / f"{paper_id}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

        def run() -> None:
            try:
                self.cli("compare", "--paper-id", str(paper_id), "--output", str(output), *self.market_args(),
                         *(["--preliminary"] if preliminary else []),
                         *(["--remote", str(self.remote)] if remote else []),
                         "--timeout-seconds", str(parity.COMPARE_SECONDS - 60), timeout=parity.COMPARE_SECONDS)
                found: dict[str, object] = {"state": "done"}
                stale = [path for path in sorted(root.glob(f"{paper_id}-*")) if path != output]  # compared() reads the latest
            except Failure as exc:
                found, stale = {"state": "failed", "error": exc.body}, [output]
            deleted = not remote and paper_id in self.parity.forgotten  # deleted meanwhile (delete): nothing is kept
            for path in [output] if deleted else stale:  # a failed one leaves nothing to read
                shutil.rmtree(path, ignore_errors=True)
            with self.lock:
                if not deleted:
                    self.comparing[key] = found

        threading.Thread(target=run, daemon=True).start()
        return {"paper_id": paper_id, "state": "comparing"}

    def remote_root(self) -> Path:
        """Where the registered remote host's comparisons are: a run's ID is that host's, so another host's of the
        same ID is apart."""
        from paper.remote import host_key
        from shared import exec_ssh
        if self.remote is None:
            raise Failure(503, "EXEC_REMOTE_UNCONFIGURED", "no remote execution host is registered")
        try:
            host = exec_ssh.Remote.load(self.remote).host
        except exec_ssh.RemoteRefusal as exc:
            raise Failure(exc.status, exc.code, exc.message) from None
        return self.compare_root() / "remote" / host_key(host)

    def compared(self, paper_id: int, remote: bool = False) -> dict:
        """A run's latest comparison: {state: none, comparing, failed (with error) or done (with result)}."""
        root = self.remote_root() if remote else self.compare_root()
        with self.lock:
            found = dict(self.comparing.get(f"{root.name}-{paper_id}" if remote else paper_id) or {})
        if found.get("state") in ("comparing", "failed"):
            return {"paper_id": paper_id, **found}
        done = sorted(root.glob(f"{paper_id}-*/comparison.json"))
        if (result := compare.read_result(done[-1]) if done else None) is None:  # it is replayed again
            return {"paper_id": paper_id, "state": "none"}
        return {"paper_id": paper_id, "state": "done", "result": result}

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
                run["recovery_declared"] = journal.derived("recovery_declared", compare.recovery_declared)
                # Held after an interruption, and its positions without a working stop (user 2026-11-17: keep it
                # held, notify at once): derived from the journal, not stored.
                since = journal.derived("held_since", lambda lines, held=journal.fell.held: compare.held_since(lines, held))
                run["held_since"], run["parity"] = since, parity.shown(self.parity.of(run["paper_id"]))
                run["unprotected"] = journal.derived("unprotected", lambda lines, since=since: unprotected(lines, since))
        found["starting"] = sorted(self.starting)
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
                elif url.path == f"{PREFIX}/starts":
                    self.json(200, daemon.start_result(query.get("op_id", "")))
                elif (found := STREAM.fullmatch(url.path)) and found[2] == "stream":
                    symbol = query.get("symbol")
                    if symbol is not None and not SYMBOL.fullmatch(symbol):
                        raise Failure(400, "USAGE_ERROR", "symbol is a Binance symbol such as BTCUSDT")
                    self.stream(int(found[1]), instrument_id(symbol) if symbol else None, resume_of(query))
                elif found and found[2] == "compare":
                    self.json(200, daemon.compared(int(found[1])))
                elif other := REMOTE_COMPARE.fullmatch(url.path):
                    self.json(200, daemon.compared(int(other[1]), remote=True))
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
                if not (self.headers.get("Content-Type") or "").startswith("application/json") or length > BODY_LIMIT:
                    raise Failure(415, "USAGE_ERROR", "a POST carries a JSON body of at most 64 KiB")
                body = json.loads(self.rfile.read(length) or b"{}")
                found = STREAM.fullmatch(urlsplit(self.path).path)
                if self.path == f"{PREFIX}/runs":  # a body that is no object names no candidate
                    self.json(200, daemon.start(body if isinstance(body, dict) else {}))
                elif found and found[2] == "stop":
                    self.json(200 if (stopped := daemon.stop(int(found[1])))["state"] == "sealed" else 202, stopped)
                elif found and found[2] == "resume":
                    self.json(200, daemon.resume_run(int(found[1])))
                elif found and found[2] == "compare":
                    if not isinstance(body, dict) or not isinstance(body.get("preliminary", False), bool):
                        raise Failure(400, "USAGE_ERROR", 'a comparison\'s body is {} or {"preliminary": true}')
                    self.json(202, daemon.compare(int(found[1]), body.get("preliminary", False)))
                elif found and found[2] == "delete":
                    self.json(200, daemon.delete(int(found[1])))
                elif other := REMOTE_COMPARE.fullmatch(urlsplit(self.path).path):
                    if body not in ({}, None):
                        raise Failure(400, "USAGE_ERROR", "a remote run's comparison's body is {}")
                    self.json(202, daemon.compare(int(other[1]), remote=True))
                else:
                    raise Failure(404, "NOT_FOUND", self.path)
            except ValueError:
                self.refuse(Failure(400, "USAGE_ERROR", "the content length or the JSON body is malformed"))
            except Failure as exc:
                self.refuse(exc)
            except Refusal as exc:
                self.refuse(Failure.refused(exc.as_dict()))

        def send_event(self, kind: str, value) -> None:
            self.wfile.write(f"event: {kind}\ndata: {json.dumps(value, default=str)}\n\n".encode())
            self.wfile.flush()

        def send_batch(self, kept: list[dict], found: dict[str, list[list]], instrument: str | None, last: bool) -> None:
            """A part of the first batch; after its `last` part, `loaded`: the page holds the journal so far."""
            self.send_event("lines", kept)
            if instrument is None:
                self.send_event("closes", found)
            if last:
                self.send_event("loaded", {})

        def send_parts(self, chunks: Iterable[list[dict]], instrument: str | None) -> None:
            """A first batch a STREAM_SECONDS' read of `chunks` at a time, the page adding each part to the first (#4609),
            and a read ends at the first part written after the page has gone (#4659)."""
            kept, found, since = list[dict](), dict[str, list[list]](), time.monotonic()
            for chunk in chunks:
                more, closes = batch(chunk, instrument)
                kept += more
                for symbol, pairs in closes.items():
                    found.setdefault(symbol, []).extend(pairs)
                if time.monotonic() - since >= STREAM_SECONDS:
                    self.send_batch(kept, found, instrument, False)
                    kept, found, since = [], {}, time.monotonic()
            self.send_batch(kept, found, instrument, True)

        def first(self, path: Path, paper_id: int, instrument: str | None, resume: Resume | None) -> tuple[int, int]:
            """Send a running run's first batch in parts, read a chunk at a time (sent_chunks) from where the page's resume
            lets it start (resume_point, #4194, #4662), else from its start, unannounced; the offset and line count reached."""
            with daemon.reading:  # one reader at a time moves the journals' offsets
                marks, bars_at = daemon.journal(paper_id).points(instrument)
            start = resume_point(path, marks, resume, bars_at) if resume else None
            reached = [0, 0]

            def following(at: int, count: int):
                reached[:] = [at, count]
                for reached[0], chunk, more in sent_chunks(path, at, instrument):
                    reached[1] += more
                    yield chunk
            if resume is not None and start is not None:
                self.send_event("resumed", {"lines": resume.lines, "bars": resume.bars})
            self.send_parts(following(0, 0) if resume is None or start is None else
                            resumed(bars_from(path, start[3], instrument, following(*start[:2])), resume, start[2]), instrument)
            return reached[0], reached[1]

        def sealed(self, row: dict, instrument: str | None, files: dict[str, bytes], seal: dict, resume: Resume | None,
                   seen: int | None) -> None:
            """A sealed run's stream from its capture, decompressed and parsed a block at a time, never whole (#4614):
            the first batch, less what the page holds, announced, when its journal is this one (resumed(): its capture
            has no marks to check that from but its end, and a comment each block ends the read once the page has gone,
            #4659), else whole in parts; or with `seen` the lines after the first `seen` a running stream sent; its
            failures and readings, then the end."""
            journal, key = [Journal()], (row["paper_id"], seal.get("stopped_ns"))
            known = daemon.sealed_readings.get(key) if seen is None else None

            def chunks(beat: bool = False):
                journal[0] = Journal()
                for block in run_journal.sealed_blocks(files):
                    lines = sealed_lines(block, instrument, None if known else journal[0])
                    if beat:
                        self.wfile.write(b": reading\n\n")
                        self.wfile.flush()
                    yield lines
            if seen is None and resume is not None:
                try:
                    kept, found = batch((line for chunk in resumed(chunks(True), resume) for line in chunk), instrument)
                    self.send_event("resumed", {"lines": resume.lines, "bars": resume.bars})
                    self.send_batch(kept, found, instrument, True)
                except NotThePage:
                    self.send_parts(chunks(), instrument)
            elif seen is None:
                self.send_parts(chunks(), instrument)
            else:
                rest: list[dict] = []
                for lines in chunks():
                    rest += lines[seen:]
                    seen = max(0, seen - len(lines))
                self.send_batch(*batch(rest, instrument), instrument, False)
            failures = failure_records(files.get(FAILURES))
            self.send_event("failures", failures)
            if not known:  # the seal paired every bar (#4614); a few runs' readings are kept (#4910)
                known = readings(row, journal[0]) | {"exceptions": sum(item["count"] for item in failures),
                                                     "late_bars": seal.get("late_bars", journal[0].late_bars)}
                daemon.sealed_readings = dict([*list(daemon.sealed_readings.items())[-(SEALED_KEPT - 1):], (key, known)])
            self.send_event("readings", equity_tail(None, known))
            self.send_event("end", seal)

        def stream(self, paper_id: int, instrument: str | None, resume: Resume | None = None) -> None:
            """Server-sent events: `lines` (the journal so far, a running run's in parts (first()), then what is appended:
            every line but the bars of other contracts), `closes` (for a stream of no contract, the Account view's: every
            contract's bar closes (batch()), all of them and then what is appended), `loaded` (once the first `lines` and
            `closes`, in one part or several, are sent), `state` (state.json as it is replaced), `failures` (the
            strategy's runtime failure records as the runner rewrites them, or the sealed capture's), `readings`
            (readings(), as they change, with the equity path's new points only: equity_tail()) and `end` (the seal)
            once the run is sealed. With `resume` the first `lines` and `closes` leave out what the page holds
            (resumed()), announced by `resumed` (the resume's `lines` and `bars`); a journal the page's does not match
            streams whole, unannounced."""
            with db.connect(daemon.profile, "reader") as conn:
                row = records.read_paper_run(conn, paper_id)
                sealed = records.seal_of(conn, paper_id)
            files = daemon.files(paper_id, "events/", FAILURES) if sealed else {}
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                if sealed is not None:
                    self.sealed(row, instrument, files, sealed, resume, None)
                    return
                directory = runs.run_dir(daemon.profile, row["paper_id"]) / "out"
                # `seen`: the journal lines read so far, the sealed capture's journal goes on from there
                offset, seen = self.first(directory / "events.jsonl", paper_id, instrument, resume)
                state_seen, failures_seen, beat, shown = 0.0, 0.0, time.monotonic(), None
                path = None  # the equity path the stream sent: each readings event carries only what follows it
                while True:
                    lines: list[dict] = []
                    for reached, chunk, count in sent_chunks(directory / "events.jsonl", offset, instrument):
                        offset, seen, lines = reached, seen + count, lines + chunk
                    kept, found = batch(lines, instrument)
                    if kept:
                        self.send_event("lines", kept)
                    if instrument is None and found:
                        self.send_event("closes", found)
                    if kept or found:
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
                        self.sealed(row, instrument, daemon.files(paper_id, "events/", FAILURES), listed["seal"], None, seen)
                        return
                    current = (listed or {}).get("readings")
                    if current is not None and _changed(current) != shown:  # a new minute, bar or fill
                        shown = _changed(current)
                        self.send_event("readings", equity_tail(path, current))
                        path = current["equity"]
                    time.sleep(STREAM_SECONDS)
            except OSError:
                pass  # the page went away
            except Refusal:
                # The ledger refused a read once the stream had begun: the stream ends rather than carry a
                # second response, and the page's reconnect hears why (its 409, above).
                pass
            finally:
                self.close_connection = True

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
    print(f"paper runs of {daemon.profile.database} at http://{host}:{port}{PREFIX}/", file=sys.stderr, flush=True)
    server.serve_forever()
