"""Private HTTP -> fixed CLI integration with fake credentials and no venue or Docker calls."""

from contextlib import ExitStack, redirect_stderr
import hashlib
import http.client
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from engine.config import RUNTIME_CONTRACT
from engine.live_errors import LiveRefusal
from live import host as host_runtime
from live import authority, configuration, control, dossier, runs, serve, state
from shared.refusals import refuse
from tests.live.authority_fixture import install, inject_cli
from tests.live.test_runs import EVIDENCE


class FootprintTests(unittest.TestCase):
    def test_the_control_does_not_load_nautilus(self):
        # The release host's long-lived `live serve`, as the Paper controller (#4902): its import, then preparing a
        # launch up to the pinned image (runs.stage reads the universe file). A clean interpreter, since this
        # suite imports Nautilus itself.
        prepare = (
            "import json, os, pathlib, tempfile; from live import runs\n"
            "class Reached(Exception): pass\n"
            "def reached(*_a, **_k): raise Reached\n"
            "runs._credentials = lambda *_a, **_k: 'binding'\n"
            "from live import dossier; dossier.candidate = lambda *_a, **_k: {'source_sha256': '0' * 64}\n"
            "runs.image.resolve = reached\n"
            "root = pathlib.Path(tempfile.mkdtemp()); os.chmod(root, 0o700)\n"
            "universe = json.dumps({'membership': {'BTCUSDT': [[0, 1]]}}).encode()\n"
            "try: runs.stage(root, 'run', None, '0' * 32, 's@1', ['BTCUSDT'], universe, root / 'c', 'image', "
            "environment='demo', drawdown_brake='0.1', duration_seconds=None, memory='1g', leverage='3', "
            "market_root=root, credential_ref='c', request_id='r')\n"
            "except Reached: pass\n"
            "else: raise SystemExit('preparation did not reach the image')\n")
        for script in ("import live.serve\n", "import live.serve\n" + prepare):
            with self.subTest(prepare=script != "import live.serve\n"):
                loaded = subprocess.run([sys.executable, "-B", "-c", script + "import sys; print('nautilus_trader' in sys.modules)"],
                                        check=True, capture_output=True, text=True).stdout.strip()
                self.assertEqual(loaded, "False")


class UnixClient(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("live-control", timeout=20)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(20)
        self.sock.connect(str(self.path))


class LiveWebControlTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lw-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.root = self.directory / "live-root"
        self.source = self.directory / "source.py"
        self.source.write_text("class Example: pass\n")
        self.universe = self.directory / "universe.json"
        self.universe.write_text("{}")
        self.config_file = self.directory / "control.json"
        self.raw = {"format": "live-control-v1", "root": str(self.root),
                    "socket": str(self.directory / "socket" / "live.sock"),
                    "research_ledger": str(self.directory / "unused-reader.json"), "research_at": "a" * 32,
                    "runtime": "ghcr.io/qoeop/trade-runtime@sha256:" + "b" * 64,
                    "universe_file": str(self.universe), "memory": "2g",
                    "defaults": {"duration_seconds": 8100, "leverage": "3"}, "market_root": "/unused-market",
                    "sources": [{"source_id": "example", "candidate": "example@1",
                                 "entry_class": "Example",
                                 "source_sha256": hashlib.sha256(self.source.read_bytes()).hexdigest(),
                                 "purpose": "controlled", "symbols": ["BTCUSDT"]}]}
        self.authority = install(self, self.root, self.raw)
        self.config_file, self.config, self.raw = self.authority.file, self.authority.config, self.authority.raw
        self.binding = self.authority.binding
        inject_cli(self, self.authority.state)
        listener = serve.listener(self.config, self.config_file, serve.Background(), binding=self.binding)
        self.server = listener.__enter__()
        self.addCleanup(listener.__exit__, None, None, None)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)

    def execute(self, *args, **kwargs):
        return control.execute(self.config, *args, binding=self.binding, **kwargs)

    def call(self, method, path, body=None):
        connection = UnixClient(self.config.socket)
        self.addCleanup(connection.close)
        payload = state.encode(body) if isinstance(body, dict) else body
        connection.request(method, path, body=payload, headers={"Host": "live-control"})
        response = connection.getresponse()
        value = json.loads(response.read())
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        return response.status, value

    def test_first_get_does_not_create_custody_and_socket_is_private(self):
        status, body = self.call("GET", "/api/live")
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["credentials"], {"live": [], "demo": []})
        self.assertEqual(list(self.root.iterdir()), [self.root / "account.lock"])
        self.assertEqual(self.config.socket.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.config.socket.parent.stat().st_mode & 0o777, 0o700)

    def test_fake_credential_lifecycle_reaches_real_cli_without_secret_response_or_replay(self):
        upload = {"request_id": "save-request-one", "environment": "live", "api_key": "fake-key-sentinel", "api_secret": "fake-secret-sentinel"}
        status, body = self.call("POST", "/api/live/credentials", upload)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["data"]["request_id"], "save-request-one")
        ref = body["data"]["credential_ref"]
        credential = self.root / "credentials" / "live" / (ref + ".json")
        self.assertEqual(json.loads(credential.read_bytes())["api_key"], upload["api_key"])
        self.assertEqual(credential.stat().st_mode & 0o777, 0o600)
        for secret in (upload["api_key"], upload["api_secret"]):
            self.assertNotIn(secret, json.dumps(body))
            self.assertEqual([path for path in self.root.rglob("*") if path.is_file() and path != credential
                              and secret.encode() in path.read_bytes()], [])
        status, removed = self.call("POST", f"/api/live/credentials/{ref}/remove", {"request_id": "remove-request-one", "environment": "live"})
        self.assertEqual(status, 200, removed)
        self.assertFalse(credential.exists())
        before = {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        status, replay = self.call("POST", "/api/live/credentials", {**upload, "api_key": "changed", "api_secret": "changed"})
        self.assertEqual(status, 200, replay)
        self.assertFalse(credential.exists())
        self.assertEqual(before, {str(path): path.read_bytes() for path in self.root.rglob("*") if path.is_file()})
        _, listing = self.call("GET", "/api/live")
        item = listing["data"]["credentials"]["live"][0]
        self.assertTrue(item["removed"])
        self.assertFalse(item["selected"])
        self.assertFalse(item["available"])

    def test_unknown_and_duplicate_fields_are_rejected_before_any_control_effect(self):
        with patch.object(serve, "command", side_effect=AssertionError("malformed body dispatched")):
            status, body = self.call("POST", "/api/live/credentials", b'{"request_id":"request-a","request_id":"request-b"}')
        self.assertEqual(status, 400)
        self.assertEqual(list(self.root.iterdir()), [self.root / "account.lock"])
        status, body = self.call("POST", "/api/live/credentials", {
            "request_id": "save-extra-field", "environment": "live", "api_key": "fake", "api_secret": "fake", "credentials_file": "/private"})
        self.assertEqual(status, 400, body)
        self.assertEqual(list(self.root.iterdir()), [self.root / "account.lock"])
        self.assertNotIn("/private", json.dumps(body))

    def test_a_full_control_reads_its_own_research_and_takes_no_material_or_passphrase(self):
        # A9, P8: material and a passphrase are an execution-only control's (tests/live/test_execution_only.py).
        body = {"request_id": "prepare-material-one", "run_id": "material", "candidate": "example@1",
                "symbols": ["BTCUSDT"], "credential_ref": "a" * 32, "config": dict(configuration.DEFAULTS),
                "dossier": {}}
        with patch.object(control, "_stage", side_effect=AssertionError("material staged")):
            self.assertEqual(self.execute("prepare", None, body)[1]["error"]["code"], "LIVE_CONFIG")
        status, body = self.execute("start", "example", {"request_id": "start-passphrase-one",
                                                         "confirm_real_orders": "d" * 64, "passphrase": "p", "paper": None})
        self.assertEqual((status, body["error"]["code"]), (400, "LIVE_CONFIG"))
        self.assertFalse(self.config.execution_only)

    def test_missing_confirmation_is_not_filled_in_by_control(self):
        with patch.object(control, "_operation", side_effect=AssertionError("missing confirmation dispatched")):
            status, body = self.execute( "start", "example", {"request_id": "start-request-one"})
        self.assertEqual(status, 400)
        self.assertEqual(list(self.root.iterdir()), [self.root / "account.lock"])
        self.assertEqual(body["error"]["code"], "LIVE_CONFIG")

    HEAD = "a" * 32
    MEMBERSHIP = {"universe_rule": "fixed", "membership": {"BTCUSDT": [[1, 2]], "ETHUSDT": [[1, 2]]}}

    def fake_research(self, stack, origin, identity):
        """Research reader (its head HEAD), market membership, image and market terms are fake; returns the
        market-terms mock."""
        stack.enter_context(patch.object(control, "_profile", return_value=object()))
        read = self.read = stack.enter_context(patch.object(runs.db, "read_as_of"))
        type(read.return_value.__enter__.return_value).resolved_commit = property(lambda _: self.HEAD)
        self.read_candidate = stack.enter_context(patch.object(runs.strategies, "read_candidate", return_value=origin))
        stack.enter_context(patch("market.universe.selection", side_effect=lambda market, at, symbols, now: (
            "c", {**self.MEMBERSHIP, "membership": {symbol: self.MEMBERSHIP["membership"].get(symbol, [])
                                                    for symbol in symbols}}, symbols)))
        stack.enter_context(patch("engine.load.load_strategy"))
        stack.enter_context(patch("live.runs.read_universe"))
        stack.enter_context(patch.object(runs.image, "resolve", return_value=identity))
        stack.enter_context(patch.object(runs.image, "inspect_runtime", return_value={}))
        stack.enter_context(patch.object(runs.image, "require_main_build"))
        stack.enter_context(patch.object(dossier, "evidence", return_value=EVIDENCE))  # test_replay_evidence reads it
        stack.enter_context(patch.object(runs.admission, "unfalsified", return_value={  # test_replay_evidence reads it
            "line": "line", "judged_on": "2026-12-01"}))
        stack.enter_context(patch.object(control.reconcile, "require"))  # the Paper run: test_reconcile asks it
        return stack.enter_context(patch.object(dossier, "market_terms", return_value={"market_day": "c", "terms": {}}))

    def test_prepare_preflight_start_reuse_original_inputs_through_operator_control(self):
        """Use real custody/protocol functions; only research, image and venue/host IO are fake."""
        _, saved = self.execute( "credential_save", None, {
            "request_id": "save-lifecycle-one", "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"})
        ref = saved["data"]["credential_ref"]
        source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        origin = {"strategy_id": "example", "revision": 1, "entry_class": "Example",
                  "source": self.source.read_bytes(), "source_sha256": source_hash}
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        body = {"request_id": "prepare-lifecycle-one", "run_id": "lifecycle", "candidate": "example@1",
                "symbols": ["BTCUSDT"], "credential_ref": ref,
                "config": {**configuration.DEFAULTS, "duration_seconds": 8100}}
        with ExitStack() as stack:
            terms = self.fake_research(stack, origin, identity)
            stack.enter_context(patch.object(runs, "_network", return_value={"network": "fake-network"}))
            runner = stack.enter_context(patch.object(runs, "inspect_runner", return_value={
                "Id": "c" * 64, "State": {"Running": True, "Status": "running"}}))
            stack.enter_context(patch.object(host_runtime, "container_identity", return_value={"Id": "c" * 64}))
            stack.enter_context(patch.object(runs, "_recycle_others"))
            docker = stack.enter_context(patch.object(host_runtime, "checked", return_value="c" * 64))
            limits = stack.enter_context(patch.object(runs.key, "require_limits"))
            status, prepared = self.execute( "prepare", None, body)
            self.assertEqual(status, 200, prepared)
            self.assertEqual(prepared["data"], {"request_id": "prepare-lifecycle-one", "action": "prepare",
                                                "run_id": "lifecycle", "credential_ref": ref})
            terms.assert_called_once_with(Path("/unused-market"), ["BTCUSDT"])  # the installed market
            directory = state.directory(self.root, "lifecycle")
            manifest = (directory / "inputs" / "manifest.json").read_bytes()
            # A later research head cannot replace the frozen commit for preflight: it reads the candidate there.
            self.HEAD = "e" * 32
            status, preflight = self.execute( "preflight", "lifecycle", {
                "request_id": "preflight-lifecycle-one"})
            self.assertEqual(status, 202, preflight)
            self.assertEqual(self.read.call_args.args[1], "a" * 32, "preflight reads the run's own research commit")
            runner.return_value = {"Id": "c" * 64, "State": {"Running": False, "Status": "exited", "ExitCode": 0}}
            status, wrong = self.execute( "start", "lifecycle", {
                "request_id": "start-wrong-source", "confirm_real_orders": "d" * 64})
            self.assertEqual(status, 400, wrong)
            self.assertEqual(wrong["error"]["code"], "LIVE_IDENTITY_CHANGED")
            status, started = self.execute( "start", "lifecycle", {
                "request_id": "start-lifecycle-one", "confirm_real_orders": source_hash})
            self.assertEqual(status, 202, started)
            duplicate_status, duplicate = self.execute( "start", "lifecycle", {
                "request_id": "start-lifecycle-one", "confirm_real_orders": source_hash})
            self.assertEqual(duplicate_status, 202, duplicate)
            self.assertEqual(docker.call_count, 2)
            self.assertEqual(limits.call_count, 2)
            # Only the start asks for the Paper reconciliation (#3894), once.
            control.reconcile.require.assert_called_once_with(self.config, "example@1", source_hash, ["BTCUSDT"])
            self.assertEqual((directory / "inputs" / "manifest.json").read_bytes(), manifest)
            launches = [row for row in runs.host_events(directory) if row["event"] == "launch_requested"]
            self.assertEqual([row["mode"] for row in launches], ["preflight", "run"])
            self.assertTrue(all(row["credentials_path"] == str((self.root / "credentials" / "live" / f"{ref}.json").resolve())
                                for row in launches))

    def test_a_new_run_starts_beside_a_damaged_run_only_once_that_is_proven_over(self):
        """#6176, by the page's own actions; only research, image and venue/host IO are fake."""
        keys = {"environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"}
        _, saved = self.execute("credential_save", None, {"request_id": "save-key-first", **keys})
        ref = saved["data"]["credential_ref"]
        source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        origin = {"strategy_id": "example", "revision": 1, "entry_class": "Example",
                  "source": self.source.read_bytes(), "source_sha256": source_hash}
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        old = {"Running": True, "Status": "running", "ExitCode": 0}
        numbers = iter(range(100))

        def act(action, run_id):
            confirmed = {"confirm_real_orders": source_hash} if action == "start" else {}
            status, body = self.execute(action, run_id, {"request_id": f"{action}-request-{next(numbers)}", **confirmed})
            return status, body.get("error", {}).get("code")

        with ExitStack() as stack:
            self.fake_research(stack, origin, identity)
            stack.enter_context(patch.object(runs, "_network", return_value={"network": "fake-network"}))
            stack.enter_context(patch.object(runs, "inspect_runner", side_effect=lambda root, run_id, *_: {
                "Id": "c" * 64, "State": old if run_id == "old" else {"Running": True, "Status": "running"}}))
            stack.enter_context(patch.object(host_runtime, "container_identity", return_value={"Id": "c" * 64}))
            for name in ("_recycle", "_recycle_others"):
                stack.enter_context(patch.object(runs, name))
            stack.enter_context(patch.object(host_runtime, "checked", return_value="c" * 64))
            stack.enter_context(patch.object(runs.key, "require_limits"))
            for run_id in ("old", "new"):
                status, body = self.execute("prepare", None, {
                    "request_id": f"prepare-request-{run_id}", "run_id": run_id, "candidate": "example@1",
                    "symbols": ["BTCUSDT"], "credential_ref": ref,
                    "config": {**configuration.DEFAULTS, "duration_seconds": 8100}})
                self.assertEqual(status, 200, body)
            self.assertEqual(act("start", "old"), (202, None))
            directory = state.directory(self.root, "old")
            (directory / "inputs" / "strategy.py").unlink()

            def held():
                with state.existing(self.root, exclusive=True) as root:
                    runs.maintain_locked(root, "old")
                    with self.assertRaisesRegex(LiveRefusal, "LIVE_CREDENTIAL_BUSY"):
                        control.credentials.remove_locked(root, "live", ref)
                self.assertEqual(runs.active_run(self.root), "old")
                self.assertEqual(act("start", "new")[1], "LIVE_CREDENTIAL_BUSY")
                self.assertEqual(self.execute("credential_save", None, {
                    "request_id": f"save-request-{next(numbers)}", **keys})[1]["error"]["code"], "LIVE_CREDENTIAL_BUSY")

            journal = directory / "out" / "events.jsonl"
            state.append(journal, "connecting", "old")
            held()  # still running
            old.update(Running=False, Status="exited")
            held()  # exited, not flat
            state.append(journal, "clean_stop", "old")
            old["ExitCode"] = 137
            held()  # flat, killed
            old["ExitCode"] = 0
            with state.existing(self.root, exclusive=True) as root:
                self.assertEqual(runs.maintain_locked(root, "old")["state"], "clean_stopped")
            for action in ("preflight", "start", "reconcile"):
                self.assertEqual(act(action, "old")[1], "LIVE_IDENTITY_CHANGED")
            lifecycle = directory / "lifecycle.jsonl"
            whole = lifecycle.read_bytes()
            lifecycle.write_bytes(b"{" + whole)
            self.assertEqual(act("start", "new")[1], "LIVE_JOURNAL_UNAVAILABLE")  # its host events
            lifecycle.write_bytes(whole)
            manifest = directory / "inputs" / "manifest.json"
            kept = manifest.read_bytes()
            manifest.write_bytes(b"{")
            self.assertEqual(act("start", "new")[1], "LIVE_CREDENTIAL_BUSY")
            manifest.write_bytes(kept)
            self.assertEqual(act("start", "new"), (202, None))
            self.assertEqual(runs.active_run(self.root), "new")
            self.assertEqual(runs.latest_launch(state.directory(self.root, "new"))["mode"], "run")

    def test_a_prepare_cut_short_is_redone_by_the_same_request_with_the_installed_market(self):
        _, saved = self.execute("credential_save", None, {
            "request_id": "save-again-one", "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"})
        ref = saved["data"]["credential_ref"]
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        body = {"request_id": "prepare-again-one", "run_id": "again", "candidate": "example@2",
                "symbols": ["BTCUSDT"], "credential_ref": ref, "config": dict(configuration.DEFAULTS)}
        original = state.write_new

        def crash(path, data):
            if path.name == "manifest.json":
                raise SystemExit("crash while staging")
            original(path, data)

        with ExitStack() as stack:
            terms = self.fake_research(stack, self.origin(), identity)
            with patch.object(state, "write_new", side_effect=crash), self.assertRaises(SystemExit):
                self.execute("prepare", None, body)
            self.assertFalse(state.directory(self.root, "again").exists())
            status, again = self.execute("prepare", None, body)
            self.assertEqual(status, 200, again)
            self.assertTrue((state.directory(self.root, "again") / "inputs" / "manifest.json").exists())
            self.assertEqual(terms.call_args_list[-1].args, (Path("/unused-market"), ["BTCUSDT"]))
            self.assertEqual(list((self.root / "staging").iterdir()), [])

    def test_a_prepare_reads_the_ledger_and_docker_while_stop_can_take_the_account_lock(self):
        # #4995: a preparation's reads (minutes) hold no lock STOP waits for; it publishes under the lock.
        _, saved = self.execute("credential_save", None, {
            "request_id": "save-unlocked-one", "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"})
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        body = {"request_id": "prepare-unlocked-one", "run_id": "unlocked", "candidate": "example@2",
                "symbols": ["BTCUSDT"], "credential_ref": saved["data"]["credential_ref"],
                "config": dict(configuration.DEFAULTS)}
        taken = []

        def inspect_runtime(*_):
            with state.existing(self.root, exclusive=True, blocking=False):
                taken.append(threading.current_thread() is threading.main_thread())
            return {}
        with ExitStack() as stack:
            self.fake_research(stack, self.origin(), identity)
            stack.enter_context(patch.object(runs.image, "inspect_runtime", side_effect=inspect_runtime))
            refusal = LiveRefusal("LIVE_CANDIDATE_FALSIFIED", "fails the closing rule")
            with patch.object(runs.admission, "unfalsified", side_effect=refusal):
                status, refused_body = self.execute("prepare", None, {**body, "request_id": "prepare-unlocked-two"})
            self.assertEqual((status, refused_body["error"]["code"]), (400, "LIVE_CANDIDATE_FALSIFIED"))
            status, prepared = self.execute("prepare", None, body)
        self.assertEqual(status, 200, prepared)
        self.assertEqual(taken.count(True), 2)  # each preparation; the control's background evidence read probes too
        self.assertTrue((state.directory(self.root, "unlocked") / "inputs" / "manifest.json").exists())
        self.assertEqual(list((self.root / "staging").iterdir()), [])

    def test_a_prepare_sent_again_while_the_first_stages_is_prepared_once(self):
        # Both attempts stage apart, without the lock; the first to publish wins and the other returns its run.
        _, saved = self.execute("credential_save", None, {
            "request_id": "save-twice-one", "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"})
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        body = {"request_id": "prepare-twice-one", "run_id": "twice", "candidate": "example@2",
                "symbols": ["BTCUSDT"], "credential_ref": saved["data"]["credential_ref"],
                "config": dict(configuration.DEFAULTS)}
        with ExitStack() as stack:
            self.fake_research(stack, self.origin(), identity)
            first = control._stage(self.config, body, body["request_id"])  # still on its way to the lock
            status, again = self.execute("prepare", None, body)
            self.assertEqual(status, 200, again)
            with state.existing(self.root, exclusive=True) as root:
                control._prepare(self.config, root, body, body["request_id"], first)
        self.assertEqual([row["event"] for row in runs.host_events(state.directory(self.root, "twice"))], ["prepared"])
        self.assertEqual(list((self.root / "staging").iterdir()), [])

    def test_private_command_uses_fixed_argv_and_stdin_only_and_discards_raw_errors(self):
        fake = {"request_id": "save-command-one", "environment": "live", "api_key": "sentinel-key", "api_secret": "sentinel-secret"}
        completed = type("Completed", (), {"returncode": 1, "stdout": b"", "stderr": b"secret-sentinel"})()
        with patch.object(serve.subprocess, "run", return_value=completed) as run:
            status, body = serve.command(self.config_file, "credential_save", None, fake)
        args, options = run.call_args
        self.assertNotIn("sentinel", " ".join(args[0]))
        self.assertNotIn("shell", options)
        self.assertNotIn("timeout", options)
        self.assertEqual(json.loads(options["input"]), fake)
        self.assertEqual(status, 502)
        self.assertNotIn("secret-sentinel", json.dumps(body))

    def test_notification_settings_reach_the_real_cli_without_a_journal_and_reads_never_carry_the_token(self):
        token = "123456789:" + "S" * 35
        status, body = self.call("POST", "/api/live/notify/telegram", {"bot_token": "malformed"})
        self.assertEqual((status, body["error"]["code"]), (400, "LIVE_NOTIFY_TOKEN"), body)
        status, body = self.call("POST", "/api/live/notify/test", {})
        self.assertEqual((status, body["error"]["code"]), (400, "LIVE_NOTIFY_UNCONFIGURED"), body)
        self.assertFalse((self.root / "requests").exists())
        state.write_new(self.root / "notify" / "telegram.json", state.encode({"bot_token": token, "chat_id": 42}))
        status, body = self.call("GET", "/api/live")
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["notify"], {"configured": True, "last_sent_ns": None, "last_error": None, "dropped": 0})
        self.assertNotIn(token, json.dumps(body))
        status, body = self.call("POST", "/api/live/notify/remove", {})
        self.assertEqual(status, 200, body)
        self.assertFalse(body["data"]["notify"]["configured"])
        self.assertNotIn(token, json.dumps(body))

    def test_control_subprocess_receives_only_the_listener_release_binding(self):
        binding = self.binding
        response = {"status": 200, "body": {"ok": True, "data": {}}}
        completed = type("Completed", (), {"returncode": 0, "stdout": state.encode(response), "stderr": b""})()
        with patch.object(serve.subprocess, "run", return_value=completed) as run:
            status, _ = serve.command(self.config_file, "stop", "example", {"request_id": "stop-bound-one"},
                                      binding=binding)
        self.assertEqual(status, 200)
        argv = run.call_args.args[0]
        self.assertEqual(argv[argv.index("--release-state") + 1], str(binding.state))
        self.assertEqual(argv[argv.index("--release-web") + 1], binding.web_name)

    def test_standby_maintenance_never_enters_existing_host_cleanup(self):
        with state.serialized(self.root):
            state.private_directory(self.root / "runs" / "retained")
        binding = self.binding
        with patch.object(serve.release, "admission_locked", side_effect=LiveRefusal("LIVE_RELEASE_UNAVAILABLE", "standby")) as admit, \
                patch.object(serve.runs, "observe_locked", side_effect=AssertionError("standby reached host maintenance")):
            serve.maintain_existing(self.config, binding=binding)
        admit.assert_called_once_with(binding, maintenance=True)

    def test_root_configuration_never_accepts_browser_supplied_runtime_or_paths(self):
        for name, value in (("runtime", "image:latest"), ("root", "relative")):
            invalid = {**self.raw, name: value}
            self.config_file.write_bytes(state.encode(invalid))
            with self.assertRaises(ValueError):
                authority.from_file(self.config_file, self.binding)

    def prepared(self, body):
        """Save a key, then prepare `body` (its request ID, run ID and choices) through the control."""
        _, saved = self.execute("credential_save", None, {
            "request_id": "save-" + body["request_id"], "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"})
        body = {**body, "credential_ref": saved["data"]["credential_ref"]}
        return body, self.execute("prepare", None, body)

    def origin(self):
        data = self.source.read_bytes()
        return {"strategy_id": "example", "revision": 2, "entry_class": "Example", "source": data,
                "source_sha256": hashlib.sha256(data).hexdigest()}

    def test_a_prepare_freezes_the_head_the_source_the_contracts_and_their_membership(self):
        identity = {"image_ref": self.config.runtime, "image_digest": "sha256:" + "b" * 64,
                    "platform": "linux/amd64", "runtime_contract": RUNTIME_CONTRACT}
        body = {"request_id": "prepare-choices-one", "run_id": "choices", "candidate": "example@2",
                "symbols": ["ETHUSDT", "BTCUSDT"], "config": {**configuration.DEFAULTS, "leverage": "5"}}
        with ExitStack() as stack:
            self.fake_research(stack, self.origin(), identity)
            body, (status, prepared) = self.prepared(body)
            self.assertEqual(status, 200, prepared)
            self.assertEqual(self.read_candidate.call_args.args[1], "example@2")
            data = state.encode({"universe_rule": "fixed", "membership": {"ETHUSDT": [[1, 2]], "BTCUSDT": [[1, 2]]}})
            directory = state.directory(self.root, "choices")
            self.assertEqual((directory / "inputs" / "universe.json").read_bytes(), data)
            stored = (directory / "inputs" / "manifest.json").read_bytes()
            manifest = json.loads(stored)
            self.assertEqual({name: manifest[name] for name in ("research_at", "symbols", "source", "universe_sha256")},
                             {"research_at": self.HEAD, "symbols": ["ETHUSDT", "BTCUSDT"],
                              "source": {"source_sha256": self.origin()["source_sha256"], "entry_class": "Example"},
                              "universe_sha256": hashlib.sha256(data).hexdigest()})
            self.assertEqual({name: manifest["config"][name] for name in configuration.CONFIG_KEYS | {"memory"}},
                             {"environment": "live", "drawdown_brake": "0.15", "duration_seconds": None, "leverage": "5",
                              "memory": configuration.RUNNER_MEMORY})
            self.assertFalse((self.root / "universes").exists())
            view = control.run_view(self.config, "choices", review=False)
            self.assertEqual((view["candidate"], view["symbols"]), ({"strategy_id": "example", "revision": "2"},
                                                                    ["ETHUSDT", "BTCUSDT"]))
            self.assertNotIn("purpose", view)  # a run's name is its manifest's candidate

            # The same request ID with other contracts or another candidate is another operation.
            status, conflict = self.execute("prepare", None, {**body, "symbols": ["BTCUSDT"]})
            self.assertEqual((status, conflict["error"]["code"]), (409, "LIVE_REQUEST_CONFLICT"), conflict)
            status, conflict = self.execute("prepare", None, {**body, "candidate": "example@1"})
            self.assertEqual((status, conflict["error"]["code"]), (409, "LIVE_REQUEST_CONFLICT"), conflict)
            # Sent again as it was, it is the original preparation, never read again at a new head.
            self.HEAD = "e" * 32
            status, repeated = self.execute("prepare", None, body)
            self.assertEqual(status, 200, repeated)
            self.assertEqual((directory / "inputs" / "manifest.json").read_bytes(), stored)
            # Another request naming the prepared run is refused: a run ID is prepared once.
            status, conflict = self.execute("prepare", None, {**body, "request_id": "prepare-choices-two"})
            self.assertEqual((status, conflict["error"]["code"]), (400, "LIVE_RUN_CONFLICT"), conflict)

    def test_an_unknown_or_unloadable_candidate_is_refused_before_any_run_or_file(self):
        with ExitStack() as stack:
            self.fake_research(stack, self.origin(), {"image_ref": self.config.runtime})
            self.read_candidate.side_effect = refuse("UNKNOWN_CANDIDATE", "no candidate example@9")
            body, (status, refused) = self.prepared({
                "request_id": "prepare-unknown-one", "run_id": "unknown", "candidate": "example@9",
                "symbols": ["BTCUSDT"], "config": dict(configuration.DEFAULTS)})
            self.assertEqual((status, refused["error"]["code"]), (400, "LIVE_SOURCE_MISSING"), refused)
            self.read_candidate.side_effect = None
            self.read_candidate.return_value = {**self.origin(), "source": b"not python ("}
            status, refused = self.execute("prepare", None, {**body, "request_id": "prepare-unknown-two"})
            self.assertEqual((status, refused["error"]["code"]), (400, "LIVE_SOURCE_MISSING"), refused)
            self.read_candidate.return_value = self.origin()
            with patch("market.universe.selection", side_effect=refuse("UNIVERSE_EMPTY", "no member")):
                status, refused = self.execute("prepare", None, {**body, "request_id": "prepare-unknown-three"})
            self.assertEqual((status, refused["error"]["code"]), (400, "LIVE_UNIVERSE"), refused)
        self.assertFalse((self.root / "universes").exists())
        self.assertFalse(state.directory(self.root, "unknown").exists())
        self.assertEqual(list((self.root / "staging").glob("*")), [])

    def test_a_browser_names_a_candidate_and_contracts_never_a_path(self):
        base = {"request_id": "prepare-path-one", "run_id": "paths", "candidate": "example@1", "symbols": ["BTCUSDT"],
                "credential_ref": "a" * 32, "config": dict(configuration.DEFAULTS)}
        cases = (({**base, "universe_file": "/etc/passwd"}, "LIVE_CONFIG"),
                 ({**base, "research_at": "a" * 32}, "LIVE_CONFIG"),
                 ({**base, "source_id": "example"}, "LIVE_CONFIG"),
                 ({**base, "candidate": "../example@1"}, "LIVE_CONFIG"),
                 ({**base, "candidate": "/etc/passwd"}, "LIVE_CONFIG"),
                 ({**base, "symbols": ["../../etc/BTCUSDT"]}, "LIVE_SYMBOLS"),
                 ({**base, "symbols": ["BTCUSDT", "BTCUSDT"]}, "LIVE_SYMBOLS"),
                 ({**base, "symbols": []}, "LIVE_SYMBOLS"),
                 ({**base, "symbols": "BTCUSDT"}, "LIVE_SYMBOLS"))
        with patch.object(control, "_prepare", side_effect=AssertionError("malformed body prepared")):
            for body, code in cases:
                with self.subTest(body=body):
                    status, refused = self.execute("prepare", None, body)
                    self.assertEqual((status, refused["error"]["code"]), (400, code), refused)
        for path in ("/api/live/candidates/../1", "/api/live/candidates/example/0",
                     "/api/live/candidates/example/1/evidence/3/btcusdt", "/api/live/candidates/example/1/evidence/3/../x",
                     "/api/live/candidates/example/1/evidence/BTCUSDT", "/api/live/candidates/example/1/evidence/126/BTCUSDT",
                     "/api/live/candidates/example/1/evidence/03/BTCUSDT"):
            with self.subTest(path=path), self.assertRaises(LiveRefusal):
                serve.read(self.config, path, serve.Background())
        self.assertEqual(list(self.root.iterdir()), [self.root / "account.lock"])

    def test_the_page_reads_a_candidate_and_its_evidence_on_chosen_contracts(self):
        with ExitStack() as stack:
            self.fake_research(stack, self.origin(), {})
            last = stack.enter_context(patch.object(control.paper_records, "last_research_symbols",
                                                    return_value={"trial_id": 4, "symbols": ["ETHUSDT", "OLDUSDT"]}))
            held = {"universe_rule": "fixed", "membership": {"ETHUSDT": [[0, 2**62]], "OLDUSDT": [[0, 1]]}}
            # #4911: the page offers what the current month's universe holds, as Paper does (paper.runs.defaults)
            with patch("market.universe.selection", return_value=("c", held, ["ETHUSDT", "OLDUSDT"])) as universe:
                status, body = self.call("GET", "/api/live/candidates/example/2")
            self.assertEqual(status, 200, body)
            self.assertEqual(body["data"], {"candidate": "example@2", "research_at": self.HEAD,
                                            "source_sha256": self.origin()["source_sha256"], "entry_class": "Example",
                                            "last_symbols": ["ETHUSDT"], "outside": ["OLDUSDT"]})
            self.assertEqual(last.call_args.args[1], self.origin()["source_sha256"])
            self.assertEqual(universe.call_args.args[:3], ({"root": str(self.config.market_root)}, None,
                                                           ["ETHUSDT", "OLDUSDT"]))
            with patch("market.universe.selection", side_effect=refuse("UNIVERSE_NOT_COVERING_WINDOW", "no month")):
                status, body = self.call("GET", "/api/live/candidates/example/2")
            self.assertEqual((status, body["data"]["last_symbols"], body["data"]["outside"]),
                             (200, ["ETHUSDT", "OLDUSDT"], None), "before the month's universe: all, and not read")
            last.return_value = None
            self.assertEqual({key: self.call("GET", "/api/live/candidates/example/2")[1]["data"][key]
                              for key in ("last_symbols", "outside")}, {"last_symbols": None, "outside": None})
            self.read_candidate.side_effect = refuse("UNKNOWN_CANDIDATE", "no candidate example@9")
            status, body = self.call("GET", "/api/live/candidates/example/9")
            self.assertEqual((status, body["error"]["code"]), (404, "LIVE_SOURCE_MISSING"), body)
            self.read_candidate.side_effect = None
            decided = {"state": "falsified", "line": "line-a", "candidate": "example@2", "judged_on": "holdout",
                       "missing": []}
            with patch.object(control.admission, "history", return_value=decided) as history:
                status, body = self.execute("history", "example@2", {})
            self.assertEqual((status, body["data"]), (200, {**decided, "research_at": self.HEAD}), body)
            self.assertEqual(history.call_args.args[1:], (self.HEAD, self.origin()["source_sha256"],
                                                          self.config.market_root), "the head preparation reads")
            self.read_candidate.side_effect = refuse("UNKNOWN_CANDIDATE", "no candidate example@9")
            self.assertEqual(self.execute("history", "example@9", {})[0], 404)
            self.read_candidate.side_effect = None
            status, body = self.call("GET", "/api/live/candidates/example/2/nothing")
            self.assertEqual((status, body["error"]["code"]), (400, "LIVE_CONFIG"), "#4911: a refusal is no 503")
            evidence = control.Evidence()
            background = serve.Background(evidence=evidence)
            with patch.object(evidence, "request", wraps=evidence.request) as asked, \
                    patch.object(control.reconcile.threading, "Thread") as thread:
                found = serve.read(self.config, "/api/live/candidates/example/2/evidence/5/ETHUSDT,BTCUSDT", background)
            self.assertEqual(found, {"state": "checking", "replays": [], "tolerance": found["tolerance"],
                                     "research_at": self.HEAD, "source_sha256": self.origin()["source_sha256"],
                                     "wallet_replays": []})
            self.assertEqual(asked.call_args.args[1], (self.HEAD, self.origin()["source_sha256"],
                                                       ("ETHUSDT", "BTCUSDT"), "5"))
            thread.assert_called_once()  # a new key starts its read now
            # A non-ASCII coin arrives percent-encoded in the path and is read as replay names it.
            with patch.object(evidence, "request", return_value={}) as asked:
                serve.read(self.config, "/api/live/candidates/example/2/evidence/3/"
                           "%E5%B8%81%E5%AE%89%E4%BA%BA%E7%94%9FUSDT,BTCUSDT", background)
            self.assertEqual(asked.call_args.args[1][2], ("币安人生USDT", "BTCUSDT"))
            # #4911: a whole pool's contracts are read, as a preparation takes them (the path admitted 100)
            pool = [f"C{index}USDT" for index in range(209)]
            with patch.object(evidence, "request", return_value={}) as asked:
                serve.read(self.config, "/api/live/candidates/example/2/evidence/3/" + ",".join(pool), background)
            self.assertEqual(asked.call_args.args[1][2], tuple(pool))

    def test_the_history_test_is_read_in_a_child_process_not_the_control(self):
        # #4840: read in the control, the closing history test OOM-killed the 768 MiB Live container.
        with patch.object(control.admission, "history", side_effect=AssertionError("history read in the control")), \
                patch.object(serve.subprocess, "run", wraps=serve.subprocess.run) as child:
            status, body = self.call("GET", "/api/live/candidates/example/2/history")  # the real child: no ledger here
        self.assertEqual((status, body["error"]["code"]), (503, "LIVE_RECORD_UNAVAILABLE"), body)
        self.assertIn("history", child.call_args.args[0])
        with patch.object(serve, "command", return_value=(200, {"ok": True, "data": {}})) as command:
            self.assertEqual(self.call("GET", "/api/live/candidates/example/2/history")[0], 200)
        self.assertEqual(command.call_args.args[1:3], ("history", "example@2"))
        self.assertEqual(command.call_args.kwargs["timeout"], serve.HISTORY_SECONDS)

    def test_a_history_read_that_does_not_answer_in_time_is_unavailable(self):
        # #4911: a whole line's read ran unbounded under the lock and the page waited for ever.
        with patch.object(serve.subprocess, "run", side_effect=serve.subprocess.TimeoutExpired("live", 1)):
            status, body = self.call("GET", "/api/live/candidates/example/2/history")
        self.assertEqual((status, body["error"]["code"]), (503, "LIVE_RECORD_UNAVAILABLE"), body)
        self.assertFalse(serve.HISTORY.locked(), "the lock is released")
        with patch.object(serve, "HISTORY_SECONDS", 0.05), patch.object(serve, "command") as command, serve.HISTORY:
            status, body = self.call("GET", "/api/live/candidates/example/2/history")
        self.assertEqual((status, body["error"]["code"]), (503, "LIVE_RECORD_UNAVAILABLE"), "waited no longer")
        command.assert_not_called()

    def test_maintenance_inspects_existing_runs_without_relaunch_or_credentials(self):
        with state.serialized(self.root):
            state.private_directory(self.root / "runs" / "retained")
        with patch.object(serve.runs, "observe_locked", return_value={"state": "running"}) as status, \
                patch.object(serve.runs, "launch_locked", side_effect=AssertionError("maintenance relaunched")), \
                patch.object(serve.runs, "_credentials", side_effect=AssertionError("maintenance read credentials")):
            serve.maintain_existing(self.config, binding=self.binding)
        status.assert_called_once_with(self.root.resolve(), "retained")
        with patch.object(serve.runs, "observe_locked", return_value={"state": "clean_stopped"}) as status, \
                patch.object(serve.runs, "maintain_locked") as maintain:
            serve.maintain_existing(self.config, binding=self.binding)
        status.assert_called_once_with(self.root.resolve(), "retained")
        maintain.assert_called_once_with(self.root.resolve(), "retained")

    def test_a_failing_maintenance_step_is_logged_once_until_it_passes_again(self):
        with state.serialized(self.root):
            state.private_directory(self.root / "runs" / "logged-once")  # a run no other test fails
        said = io.StringIO()
        with redirect_stderr(said), patch.object(serve.control, "key_check_due", return_value=False):
            with patch.object(serve.runs, "observe_locked", side_effect=OSError("disk gone")):
                serve.maintain_existing(self.config, binding=self.binding)
                serve.maintain_existing(self.config, binding=self.binding)
            self.assertEqual(serve.refusal("logged-once"), "OSError", "what a notice of the run names")
            with patch.object(serve.runs, "observe_locked", return_value={"state": "running", "mode": "run"}), \
                    patch.object(serve.runs, "write_months_locked", side_effect=OSError("market unreadable")):
                serve.maintain_existing(self.config, binding=self.binding)
            self.assertIsNone(serve.refusal("logged-once"))
            with patch.object(serve.runs, "observe_locked", return_value={"state": "running", "mode": "run"}), \
                    patch.object(serve.runs, "write_months_locked", side_effect=OSError("market unreadable")):
                serve.maintain_existing(self.config, binding=self.binding)
            with patch.object(serve.runs, "observe_locked", return_value={"state": "running", "mode": "run"}), \
                    patch.object(serve.runs, "write_months_locked"):
                serve.maintain_existing(self.config, binding=self.binding)
        self.assertEqual([line for line in said.getvalue().splitlines() if "logged-once" in line], [
            "live run logged-once: maintenance failed (OSError: disk gone); the next pass retries",
            "live run logged-once: membership write failed (OSError: market unreadable); the next pass retries",
            "live run logged-once: maintenance passes again",
            "live run logged-once: membership write passes again"])

    def test_maintenance_writes_the_next_months_membership_for_a_run_that_may_still_enter(self):
        with state.serialized(self.root):
            state.private_directory(self.root / "runs" / "retained")
        cases = (({"state": "running", "mode": "run"}, 1), ({"state": "interrupted", "mode": "run"}, 1),
                 ({"state": "running", "mode": "reconcile"}, 0), ({"state": "clean_stopped", "mode": "run"}, 0))
        for observed, calls in cases:
            with self.subTest(observed=observed), \
                    patch.object(serve.runs, "observe_locked", return_value=observed), \
                    patch.object(serve.control, "restart_interrupted_locked") as restart, \
                    patch.object(serve.control, "check_key_locked"), \
                    patch.object(serve.runs, "write_months_locked", side_effect=OSError("market unreadable")) as months:
                serve.maintain_existing(self.config, binding=self.binding)  # a failed write is retried next pass
                self.assertEqual(months.call_count, calls)
                if calls:
                    self.assertEqual(months.call_args.args[:3], (self.root.resolve(), "retained", self.config.market_root))
                self.assertEqual(restart.call_count, int(observed["state"] == "interrupted"))  # the pass goes on

    def test_second_listener_cannot_replace_the_existing_socket(self):
        inode = self.config.socket.stat().st_ino
        with self.assertRaises(OSError):
            with serve.listener(self.config, self.config_file, serve.Background()):
                self.fail("second listener accepted")
        self.assertEqual(self.config.socket.stat().st_ino, inode)
