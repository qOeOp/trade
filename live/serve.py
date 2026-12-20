"""Private Unix-socket HTTP adapter; every write goes through the fixed Live CLI."""

from __future__ import annotations

from contextlib import contextmanager, suppress
import errno
from functools import partial
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
from typing import Any
import re
import signal
import socket
import socketserver
import stat
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlsplit

from engine.live_errors import LiveRefusal
from shared.http import send_json, trusted
from live import authority, configuration, control, credentials, daily, notify, prices as market_prices, reconcile, release, runs, state
from live import wallet_replay


MAX_BODY = 64 * 1024
# An execution-only control's preparation carries the run's material (live.dossier), its source of up to 8 MiB
# (ledger.strategies.MAX_SOURCE_BYTES) included.
MATERIAL_BODY = 16 * 1024 * 1024
# What an execution-only control's socket refuses: the host's owner types the API keys there (deploy/remote/live-key;
# the owner, 2026-12-20: 「在远程主机上输入」), never over the execution interface.
ON_HOST = frozenset({"credential_save", "credential_remove"})
# Capture groups of the module patterns: only these reach the fixed CLI's --target.
RUN, REF = ("(" + pattern.pattern.removesuffix(r"\Z") + ")" for pattern in (state.RUN_ID, credentials.REF))
ACTION = "(" + "|".join(sorted(control.RUN_ACTIONS)) + ")"
# A candidate strategy_id/revision (configuration.CANDIDATE), and contracts as SYMBOL,SYMBOL… in the path's
# percent-encoding (a non-ASCII coin arrives as its UTF-8 bytes), which configuration.symbols checks once decoded.
CANDIDATE = r"/api/live/candidates/([A-Za-z0-9][A-Za-z0-9_.-]{0,99})/([1-9][0-9]{0,8})"
# As many as a preparation takes (configuration.symbols): a whole pool's are read too (#4911); http.server bounds the
# request line at 64 KiB.
SYMBOLS = r"[A-Za-z0-9%]+(?:,[A-Za-z0-9%]+)*"
# A run's chart: an environment, a contract (percent-encoded as SYMBOLS) and a window in ms (prices.minutes).
MINUTES = r"/api/live/minutes/(live|demo)/([A-Za-z0-9%]+)/([0-9]{1,15})/([0-9]{1,15})"
LEVERAGE = r"[1-9][0-9]{0,2}"  # a run's leverage as the page types it; control.evidence_view bounds it
WALLET = r"[0-9]{1,13}(?:\.[0-9]{1,2})?"  # a wallet balance in USDT a replay starts from; wallet_replay.balance bounds it
HISTORY = threading.Lock()  # one closing history test read at a time (do_GET)
# How long a closing history test read waits for the one before it, and then runs, before the page is told Live could
# not read it now (503; the page asks again): a read never holds the page, or the reads behind it, for ever (#4911).
HISTORY_SECONDS = 60
# A run's material for the IDE's remote Live (control.material): the closing history test, as above, then the
# execution image's probes and the replay evidence; the first probe may pull the image.
MATERIAL_SECONDS = 900
NOTIFY = {"/api/live/notify/telegram": "notify_save", "/api/live/notify/test": "notify_test",
          "/api/live/notify/remove": "notify_remove"}


def decode(data: bytes, limit: int = MAX_BODY) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    def constant(_):
        raise ValueError

    try:
        if len(data) > limit:
            raise ValueError
        result = json.loads(data, object_pairs_hook=unique, parse_constant=constant)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (ValueError, RecursionError):
        raise configuration.fail() from None


def command(config_file: Path, action: str, target: str | None, body: dict, *,
            binding: release.Binding | None = None, timeout: float | None = None) -> tuple[int, dict]:
    """The fixed CLI's answer to one web command; `timeout` (only for a read) kills a child that has not answered."""
    argv = [sys.executable, "-m", "cli.main", "live", "web-command", "--configuration", str(config_file),
            "--action", action]
    if target is not None:
        argv += ["--target", target]
    if binding is not None:
        argv += ["--release-state", str(binding.state), "--release-web", binding.web_name]
    # No shell, no secret argv/env, and no timeout on an operation, which would kill one accepted.
    # Browser/proxy disconnects do not cancel this control command.
    try:
        bound: dict[str, Any] = {} if timeout is None else {"timeout": timeout}
        result = subprocess.run(argv, input=state.encode(body), capture_output=True, check=False, **bound)
        value = json.loads(result.stdout) if result.returncode == 0 else None
        if (not isinstance(value, dict) or type(value.get("status")) is not int
                or not 200 <= value["status"] <= 599 or not isinstance(value.get("body"), dict)
                or type(value["body"].get("ok")) is not bool):
            raise ValueError
        return value["status"], value["body"]
    except subprocess.TimeoutExpired:  # a read only: the child is killed
        return 503, control.error("LIVE_RECORD_UNAVAILABLE")
    except (OSError, ValueError):
        return 502, control.error("LIVE_RECORD_UNAVAILABLE", body.get("request_id"))


def write_route(path: str) -> tuple[str, str | None]:
    if path == "/api/live/credentials":
        return "credential_save", None
    if path == "/api/live/runs":
        return "prepare", None
    if path in NOTIFY:
        return NOTIFY[path], None
    match = re.fullmatch(r"/api/live/credentials/" + REF + r"/remove", path)
    if match:
        return "credential_remove", match[1]
    match = re.fullmatch(r"/api/live/runs/" + RUN + "/" + ACTION, path)
    if match:
        return match[2], match[1]
    raise configuration.fail()


def read(config: configuration.Configuration, path: str, *, binding: release.Binding | None = None,
         evidence: control.Evidence | None = None, reconciliation: reconcile.Reconciliation | None = None,
         replays: wallet_replay.WalletReplays | None = None, prices: market_prices.Marks | None = None,
         start: bool = False) -> dict:
    """A GET's answer; `start` (a POST from the page, live_proxy's same-origin and token check) is the only way to the
    `/wallet/<W>` path, which starts a replay at that wallet. The listing carries its running runs' mark prices, read
    by the serving control (`prices`) in the background."""
    if path == "/api/live":
        result = control.listing(config, binding=binding)
        result["marks"] = {} if prices is None else prices.view(market_prices.wanted(result))
        return result
    match = re.fullmatch(CANDIDATE + r"(?:/(paper)/(" + SYMBOLS + r")|/(evidence)/(" + LEVERAGE + ")/("
                         + SYMBOLS + ")(?:/wallet/(" + WALLET + "))?)?", path)
    if match and bool(match[8]) != start:
        raise configuration.fail()
    if match and config.execution_only:  # the workstation reads a candidate's research for this control
        raise state.fail("LIVE_EXECUTION_ONLY", "this Live control reads no research ledger")
    if match:
        ref = f"{match[1]}@{match[2]}"
        if match[3]:
            if reconciliation is None:  # derived only by the serving control, in the background
                raise state.fail("LIVE_RECORD_UNAVAILABLE", "Paper runs are compared by the serving Live control")
            return control.paper_view(config, reconciliation, ref, configuration.symbols(unquote(match[4]).split(",")))
        if match[5]:
            if evidence is None:  # read only by the serving control, in the background
                raise state.fail("LIVE_RECORD_UNAVAILABLE", "replay evidence is read by the serving Live control")
            if match[8] and replays is None:  # replayed only by the serving control, in the background
                raise state.fail("LIVE_RECORD_UNAVAILABLE", "the serving Live control replays at the wallet")
            return control.evidence_view(config, evidence, ref, configuration.symbols(unquote(match[7]).split(",")),
                                         match[6], replays, match[8])
        return control.candidate(config, ref)
    match = None if start else re.fullmatch(MINUTES, path)
    if match:  # a run's chart, at its own environment's venue
        [symbol] = configuration.symbols([unquote(match[2])])
        return {"minutes": market_prices.minutes(match[1], symbol, int(match[3]), int(match[4]))}
    match = None if start else re.fullmatch(r"/api/live/runs/" + RUN, path)
    if match:
        return control.run_view(config, match[1])
    raise configuration.fail()


def handler(config_file: Path, config: configuration.Configuration, *, binding: release.Binding | None = None,
            evidence: control.Evidence | None = None, reconciliation: reconcile.Reconciliation | None = None,
            replays: wallet_replay.WalletReplays | None = None, prices: market_prices.Marks | None = None):
    class Handler(BaseHTTPRequestHandler):
        def answer(self, status: int, value: dict):
            with suppress(OSError):
                send_json(self, status, state.encode(value), close=True)

        def route(self):
            url = urlsplit(self.path)
            if not trusted(self, ("live-control",)) or url.query or url.fragment:
                raise configuration.fail()
            return url.path

        def do_GET(self):
            try:
                path = self.route()
                if found := re.fullmatch(CANDIDATE + "/material/(" + LEVERAGE + ")/(" + SYMBOLS + ")", path):
                    # A workstation's research-only control only (control.execute), in the same child as a history
                    # test and one at a time with them: it runs that test first.
                    if not config.admission_only or not HISTORY.acquire(timeout=MATERIAL_SECONDS):
                        self.answer(400 if not config.admission_only else 503, control.error(
                            "LIVE_CONFIG" if not config.admission_only else "LIVE_RECORD_UNAVAILABLE"))
                        return
                    try:
                        answered = command(config_file, "material", f"{found[1]}@{found[2]}",
                                           {"symbols": unquote(found[4]).split(","), "leverage": found[3]},
                                           binding=binding, timeout=MATERIAL_SECONDS)
                    finally:
                        HISTORY.release()
                    self.answer(*answered)
                    return
                if found := re.fullmatch(CANDIDATE + "/history", path):
                    # The closing history test runs in a child the kernel kills first, one at a time: its memory is
                    # never the control's (#4840). Each wait is bounded (HISTORY_SECONDS).
                    if not HISTORY.acquire(timeout=HISTORY_SECONDS):
                        self.answer(503, control.error("LIVE_RECORD_UNAVAILABLE"))
                        return
                    try:
                        answered = command(config_file, "history", f"{found[1]}@{found[2]}", {}, binding=binding,
                                           timeout=HISTORY_SECONDS)
                    finally:
                        HISTORY.release()
                    self.answer(*answered)
                    return
                result = read(config, path, binding=binding, evidence=evidence, reconciliation=reconciliation,
                              replays=replays, prices=prices)
                self.answer(200, {"ok": True, "data": result})
            except Exception as exc:
                code = exc.code if isinstance(exc, LiveRefusal) else "LIVE_RECORD_UNAVAILABLE"
                self.answer(control.read_status(code), control.error(code))

        def do_POST(self):
            try:
                path = self.route()
                action, target = ("wallet", None) if "/wallet/" in path else write_route(path)
                limit = MATERIAL_BODY if config.execution_only and action == "prepare" else MAX_BODY
                lengths = self.headers.get_all("Content-Length", [])
                if (self.headers.get("Transfer-Encoding") or len(lengths) != 1
                        or not lengths[0].isascii() or not lengths[0].isdigit()
                        or int(lengths[0]) > limit):
                    raise configuration.fail()
                length = int(lengths[0])
                data = self.rfile.read(length)
                if len(data) != length:
                    raise configuration.fail()
                body = decode(data, limit)
            except Exception:
                self.answer(400, control.error("LIVE_CONFIG"))
                return
            if config.execution_only and action in ON_HOST:
                self.answer(403, control.error("LIVE_KEY_ON_HOST", body.get("request_id")))
                return
            if action == "wallet":  # the serving control starts it in the background; no command process
                try:
                    found = read(config, path, binding=binding, evidence=evidence, reconciliation=reconciliation,
                                 replays=replays, start=True)
                    self.answer(200, {"ok": True, "data": found})
                except Exception as exc:
                    self.answer(400 if not isinstance(exc, LiveRefusal) or exc.code == "LIVE_CONFIG" else 409,
                                control.error(exc.code if isinstance(exc, LiveRefusal) else "LIVE_RECORD_UNAVAILABLE"))
                return
            status, result = command(config_file, action, target, body, binding=binding)
            self.answer(status, result)

        def do_other(self):
            self.answer(405, control.error("LIVE_CONFIG"))

        do_DELETE = do_PUT = do_PATCH = do_HEAD = do_other

        def log_message(self, *args):
            pass  # Never log a request target, uploaded body, upstream failure, or credential.

    return Handler


class Server(socketserver.ThreadingUnixStreamServer):
    # Closing the listener must wait for accepted HTTP handlers and their fixed
    # CLI subprocesses. A lost browser response cannot terminate accepted work.
    daemon_threads = False

    def handle_error(self, request, client_address):
        # The safe response is the interface; arbitrary exception text is not a log API.
        pass


@contextmanager
def listener(config: configuration.Configuration, config_file: Path, *, binding: release.Binding | None = None,
             evidence: control.Evidence | None = None, reconciliation: reconcile.Reconciliation | None = None,
             replays: wallet_replay.WalletReplays | None = None, prices: market_prices.Marks | None = None):
    directory = state.private_directory(config.socket.parent)
    # This empty process lease protects only this socket inode. Account operations still
    # use the original account.lock, never this lease or a second lifecycle mutex.
    with state.lock(directory / "listener.lock", blocking=False, regular=configuration.fail) as leased:
        if not leased:
            raise BlockingIOError(errno.EWOULDBLOCK, "another control holds the listener lease")
        if os.path.lexists(config.socket):
            old = config.socket.lstat()
            if not stat.S_ISSOCK(old.st_mode) or old.st_uid != os.geteuid():
                raise configuration.fail()
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                probe.settimeout(1)
                try:
                    probe.connect(str(config.socket))
                except OSError as exc:
                    if exc.errno != errno.ECONNREFUSED:
                        raise configuration.fail() from None
                else:
                    raise configuration.fail()  # An existing listener is never stopped or replaced.
            if config.socket.lstat().st_ino != old.st_ino:
                raise configuration.fail()
            config.socket.unlink()
        server = Server(str(config.socket), handler(config_file, config, binding=binding, evidence=evidence,
                                                    reconciliation=reconciliation, replays=replays, prices=prices))
        # A workstation's research-only control runs as the workstation's user; the IDE reaches its socket by that
        # user's group (deploy/compose.yaml). Every other control's socket is its owner's alone.
        os.chmod(config.socket, 0o660 if config.admission_only else 0o600)
        identity = config.socket.stat().st_ino
        try:
            yield server
        finally:
            server.server_close()
            if config.socket.exists() and config.socket.lstat().st_ino == identity:
                config.socket.unlink()


# The failure each run's last maintenance step ended in and its code, so a step that keeps failing is logged once.
_failing: dict[str, tuple[str, str]] = {}


def _failed(step: str, exc: Exception) -> None:
    said = f"{type(exc).__name__}: {exc}"
    if _failing.get(step, ("", ""))[0] != said:  # once per step and failure, not every pass
        print(f"live run {step} failed ({said}); the next pass retries", file=sys.stderr)
    _failing[step] = said, exc.code if isinstance(exc, LiveRefusal) else type(exc).__name__


def refusal(run_id: str) -> str | None:
    """The code the last maintenance pass over the run ended in, None when it passed."""
    return _failing.get(f"{run_id}: maintenance", ("", None))[1]


def _passed(step: str) -> None:
    if _failing.pop(step, None) is not None:
        print(f"live run {step} passes again", file=sys.stderr)


def maintain_existing(config: configuration.Configuration, *, binding: release.Binding | None = None) -> None:
    """Inspect and finish existing host runs, and start an interrupted one again (control.restart_interrupted_locked:
    the runner reads the venue; the control reads no credential, only passes the run's own credential file)."""
    for run_id in state.listed(config.root):
        try:
            scope = authority.retained(config, binding)
            due = False
            with scope.mutation(maintenance=True) as root:
                observed = runs.observe_locked(root, run_id)
                if (observed["state"] in ("running", "interrupted") and observed.get("mode") == "run"
                        and not config.execution_only):  # no market here: the workstation sends them (design §8.5)
                    # the next month's membership, before a start reads it (engine.membership); until it is written
                    # the runner denies entries on the contract, and the next pass retries
                    try:
                        runs.write_months_locked(root, run_id, config.market_root, time.time_ns())
                    except Exception as exc:
                        _failed(f"{run_id}: membership write", exc)
                    else:
                        _passed(f"{run_id}: membership write")
                if observed["state"] == "interrupted":
                    control.restart_interrupted_locked(root, run_id, time.time_ns())
                elif observed["state"] == "running" and observed["mode"] == "run":
                    due = control.key_check_due(run_id, time.monotonic())
                elif observed["state"] != "running":
                    runs.maintain_locked(root, run_id)
            if due:  # read outside the lock, journalled under it if the run still trades (control.read_key)
                code = control.read_key(config.root, run_id)
                with scope.mutation(maintenance=True) as root:
                    observed = runs.observe_locked(root, run_id)
                    if observed["state"] == "running" and observed["mode"] == "run":
                        control.check_key_locked(root, run_id, time.monotonic(), code)
        except Exception as exc:  # Unknown remains retained; the next pass tries again.
            _failed(f"{run_id}: maintenance", exc)
        else:
            _passed(f"{run_id}: maintenance")


def admission_root(config_file: Path) -> None:
    """A workstation's research-only control's root, made with its account lock on its first start: it holds no run,
    only the working directories of its replays at a wallet and its Paper comparisons."""
    from deploy import live_configuration as installed
    value = installed.read_object(config_file)
    if value.get("format") != installed.ADMISSION:
        return
    root = state.private_directory(Path(installed.admission_snapshot(config_file)["root"]))
    with suppress(FileExistsError):
        os.close(os.open(root / "account.lock", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    if tmp := os.environ.get("TMPDIR"):  # beside the root, under the mount root its docker-api admits
        state.private_directory(Path(tmp))


def serve(config_file: Path, *, binding: release.Binding | None = None,
          compare: Any = None, held_since: Any = None) -> None:
    """Serve the control `config_file` names. `compare` and `held_since` are paper.compare's (Paper sits beside Live in
    the package layers): a workstation's research-only control compares Paper runs in its own process
    (reconcile.compare_one), as it replays at a wallet (wallet_replay.replay_one), through its own docker-api."""
    if binding is None:
        admission_root(config_file)
    scope = authority.from_file(config_file, binding)
    config = scope.config
    with state.existing(config.root):
        scope.retained()
    done = threading.Event()

    def maintain():
        while not done.is_set():
            maintain_existing(config, binding=binding)
            done.wait(10)

    def notifier():
        # Its own thread: a slow or failing Telegram call never delays run maintenance.
        while not done.is_set():
            notify.tick(config, stop=done.is_set, refusal=refusal)
            done.wait(10)

    evidence = control.Evidence()
    if config.admission_only:  # no child container of its own image: docker-api admits none (deploy/compose.yaml)
        reconciliation = reconcile.Reconciliation(partial(reconcile.in_process, compare=compare,
                                                          held_since=held_since))
        replays = wallet_replay.WalletReplays(wallet_replay.in_process)
    else:
        # Asked by the page and by a run's start (live.reconcile.require); each ask starts a check in its own thread.
        reconciliation = reconcile.Reconciliation()
        # Asked by the page (a wallet to replay at) and by preparation (wallet_replay.ask); each replay in its own
        # container.
        replays = wallet_replay.WalletReplays()

    # Asked by the page's listing; read from Binance's public endpoint in its own thread while a page asks.
    prices = market_prices.Marks()

    def pricer():
        while not done.is_set():
            prices.refresh()
            done.wait(market_prices.REFRESH_SECONDS)

    def reader():
        # Its own thread: reading replay evidence runs the execution image's probe, never delaying a request.
        while not done.is_set():
            evidence.check(config)
            done.wait(60)

    def comparer():
        # Its own thread and its own container (live.daily): a day's comparison never delays maintenance or a
        # request, and its memory is never the control's.
        # A host where no run needs a comparison (daily.needed) starts none.
        last = None
        while not done.is_set():
            last = daily.tick(config.root, config.market_root, time.time_ns(), last)
            done.wait(60)

    previous = {}
    try:
        with listener(config, config_file, binding=binding, evidence=evidence,
                      reconciliation=reconciliation, replays=replays, prices=prices) as server:
            worker = threading.Thread(target=maintain)
            sender = threading.Thread(target=notifier)
            checker = threading.Thread(target=reader, daemon=True)
            pricing = threading.Thread(target=pricer, daemon=True)
            # A daemon: a release that stops this control does not wait for a comparison, which holds its own lock.
            comparing = threading.Thread(target=comparer, daemon=True)
            stopping = threading.Event()
            shutdown_thread: threading.Thread | None = None

            def shutdown(*_):
                nonlocal shutdown_thread
                done.set()
                if stopping.is_set():
                    return
                stopping.set()
                # BaseServer.shutdown waits for serve_forever, so it must not run on
                # the signal handler's main thread. Neither signal is forwarded to CLI.
                shutdown_thread = threading.Thread(target=server.shutdown)
                shutdown_thread.start()

            previous = {sig: signal.signal(sig, shutdown) for sig in (signal.SIGTERM, signal.SIGINT)}
            if not config.admission_only:  # it holds no run, notification or price to keep
                worker.start()
                sender.start()
                pricing.start()
            if not config.execution_only:  # the workstation reads replays and compares for an execution-only one
                checker.start()
                if not config.admission_only:
                    comparing.start()
            try:
                server.serve_forever()
            finally:
                done.set()
                if not config.admission_only:
                    worker.join()
                    sender.join()
                if shutdown_thread is not None:
                    shutdown_thread.join()
    finally:
        # Keep repeated termination signals harmless throughout handler/CLI drain,
        # including listener.server_close(), before restoring the caller's handlers.
        for sig, old in previous.items():
            signal.signal(sig, old)
