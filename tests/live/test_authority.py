"""Installed authority counterexamples, isolated roots and fake credentials only."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cli import main as cli
from deploy.release_host import durable_json, route_config
from engine.live_errors import LiveRefusal
from live import host as host_runtime
from live import authority, control, notify, release, runs, serve, state
from tests.live.authority_fixture import WEB, inject_cli, install, launch
from tests.helpers import refused

OTHER = "trade-release-web-" + "b" * 40
AGENT = {"agent_before": "trade-release-agent-" + "d" * 40}


def prepared(root, run_id="original"):
    directory = root / "runs" / run_id
    for name in ("inputs", "out"):
        state.private_directory(directory / name)
    source, universe = b"class Example: pass\n", b"{}"
    state.write_new(directory / "inputs/strategy.py", source)
    state.write_new(directory / "inputs/universe.json", universe)
    manifest = {"format": runs.MANIFEST_FORMAT, "run_id": run_id, "research_at": "a" * 32,
                "source": {"entry_class": "Example", "source_sha256": hashlib.sha256(source).hexdigest()},
                "universe_sha256": hashlib.sha256(universe).hexdigest(),
                "runtime": {"image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64,
                            "platform": "linux/amd64"},
                "candidate": {"strategy_id": "example", "revision": 1},
                "symbols": ["BTCUSDT"], "config": {"memory": "2g", "duration_seconds": 60}, "credential_binding": "f" * 64,
                "evidence": [{"trial_id": 1, "starting_balance_usdt": "100", "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "a" * 64}]}
    state.write_new(directory / "inputs/manifest.json", state.encode(manifest))
    state.append(directory / "lifecycle.jsonl", "prepared", run_id, credential_ref="a" * 32)
    return directory, manifest


class InstalledAuthorityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="la-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name).resolve()
        self.root = self.work / "live-root"
        self.fixture = install(self, self.root, mock_inventory=False)
        self.scope = authority.from_file(self.fixture.file, self.fixture.binding)
        self.no_containers = patch.object(host_runtime, "checked", return_value="")
        self.no_containers.start()
        self.addCleanup(self.no_containers.stop)

    def files(self):
        return {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def refused(self, action, code="LIVE_RELEASE_UNAVAILABLE"):
        self.assertEqual(refused(action, error=LiveRefusal).code, code)

    def test_missing_snapshot_never_falls_back_or_reads_credentials(self):
        self.fixture.file.unlink()
        before = self.files()
        with patch.object(runs, "_credentials", side_effect=AssertionError("key read")), \
                patch.object(runs, "launch_locked", side_effect=AssertionError("venue launch")):
            for mode in ("preflight", "run", "reconcile"):
                self.refused(lambda: launch(self.root, "original", Path("unused-key"), mode, scope=self.scope))
        self.assertEqual(before, self.files())

    def test_alternate_root_and_environment_overrides_do_not_create_a_second_namespace(self):
        alternate = self.work / "other"
        with patch.dict(os.environ, {"LIVE_ROOT": str(alternate), "LIVE_AUTHORITY": str(self.fixture.file),
                                     "TRADE_RELEASE_STATE": str(self.fixture.state)}):
            self.refused(lambda: launch(alternate, "original", Path("unused-key"), "run", scope=self.scope))
        self.assertFalse(alternate.exists())

    def test_unbound_and_copied_configurations_do_not_obtain_authority(self):
        self.refused(lambda: authority.retained(self.fixture.config, None))
        copy = self.work / "copied.json"
        copy.write_bytes(self.fixture.file.read_bytes())
        self.refused(lambda: authority.from_file(copy, self.fixture.binding))
        self.refused(lambda: authority.from_file(self.fixture.file, release.Binding(self.work / "elsewhere", WEB)))

    def test_missing_lock_is_not_recreated_by_a_new_effect(self):
        (self.root / "account.lock").unlink()
        self.refused(lambda: authority.from_file(self.fixture.file, self.fixture.binding))
        status, body = control.execute(self.fixture.config, "credential_save", None,
                                       {"request_id": "missing-lock-save", "environment": "live", "api_key": "fake", "api_secret": "fake"},
                                       binding=self.fixture.binding)
        self.assertEqual((status, body["error"]["code"]), (503, "LIVE_RELEASE_UNAVAILABLE"))
        self.assertFalse((self.root / "account.lock").exists())
        self.assertFalse((self.root / "credentials").exists())

    def test_snapshot_and_inode_are_rechecked_after_capture(self):
        scope = authority.from_file(self.fixture.file, self.fixture.binding)
        original = self.fixture.file.read_bytes()
        changed = state.read(self.fixture.file)
        changed["runtime"] = "ghcr.io/qoeop/trade-runtime@sha256:" + "c" * 64
        durable_json(self.fixture.file, changed)
        self.refused(scope.retained)
        self.fixture.file.write_bytes(original)
        replacement = self.root / "replacement"
        state.write_new(replacement, b"")
        replacement.replace(self.root / "account.lock")
        self.refused(scope.retained)

    def test_release_transaction_and_retired_owner_cannot_admit_new_effects(self):
        scope = authority.from_file(self.fixture.file, self.fixture.binding)
        durable_json(self.fixture.state / "transaction.json", {"candidate": OTHER, "previous": WEB, **AGENT})
        self.refused(lambda: scope.admit_locked(self.root))
        scope.admit_locked(self.root, maintenance=True)
        (self.fixture.state / "transaction.json").unlink()
        durable_json(self.fixture.state / "router/active.json", route_config(OTHER))
        self.refused(lambda: scope.admit_locked(self.root))
        self.refused(lambda: scope.admit_locked(self.root, maintenance=True))

    def test_a_retired_control_saves_nothing_new_or_sent_again(self):
        body = {"request_id": "original-save", "environment": "live", "api_key": "fake-key", "api_secret": "fake-secret"}
        first = control.execute(self.fixture.config, "credential_save", None, body, binding=self.fixture.binding)
        self.assertEqual(first[0], 200, first)
        durable_json(self.fixture.state / "router/active.json", route_config(OTHER))
        before = self.files()
        for request_id in ("original-save", "new-upload"):
            status, refused = control.execute(self.fixture.config, "credential_save", None,
                                              {**body, "request_id": request_id}, binding=self.fixture.binding)
            self.assertEqual((status, refused["error"]["code"]), (503, "LIVE_RELEASE_UNAVAILABLE"))
        self.assertEqual(before, self.files())

    def test_a_retired_control_changes_no_notification_settings(self):
        state.private_directory(self.root / "notify")
        state.write_new(self.root / "notify/telegram.json", state.encode({"bot_token": "fake", "chat_id": 1}))
        durable_json(self.fixture.state / "router/active.json", route_config(OTHER))
        before = self.files()
        with patch.object(notify, "telegram", side_effect=AssertionError("Telegram called")):
            for action, body in (("notify_save", {"bot_token": "1:" + "A" * 35}), ("notify_test", {}),
                                 ("notify_remove", {})):
                status, refused = control.execute(self.fixture.config, action, None, body, binding=self.fixture.binding)
                self.assertEqual((status, refused["error"]["code"]), (503, "LIVE_RELEASE_UNAVAILABLE"), action)
        self.assertEqual(before, self.files())

    def test_a_release_committed_during_a_telegram_call_refuses_the_settings_write(self):
        def committed_meanwhile(token, method, payload):
            durable_json(self.fixture.state / "router/active.json", route_config(OTHER))
            return {"ok": True, "result": [{"update_id": 1, "message": {"chat": {"id": 7, "type": "private"}}}]}

        execute = notify.execute
        with patch.object(notify, "execute", lambda *a, **k: execute(*a, **k, call=committed_meanwhile)):
            status, refused = control.execute(self.fixture.config, "notify_save", None, {"bot_token": "1:" + "A" * 35},
                                              binding=self.fixture.binding)
        self.assertEqual((status, refused["error"]["code"]), (503, "LIVE_RELEASE_UNAVAILABLE"))
        self.assertFalse((self.root / "notify/telegram.json").exists())

    def test_actual_web_command_child_preserves_original_stop_without_current_authority(self):
        directory, manifest = prepared(self.root)
        inject_cli(self, self.fixture.state)
        durable_json(self.fixture.state / "router/active.json", route_config(OTHER))
        for kind in ("rolled-back", "retired"):
            with self.subTest(kind=kind):
                if kind == "rolled-back":  # this control's release is being rolled back to OTHER
                    durable_json(self.fixture.state / "transaction.json", {"candidate": WEB, "previous": OTHER, **AGENT})
                else:
                    (self.fixture.state / "transaction.json").unlink()
                status, response = serve.command(self.fixture.file, "stop", "original", {"request_id": f"stop-{kind}-request"},
                                                  binding=self.fixture.binding)
                self.assertEqual(status, 200, response)
                self.assertTrue((directory / "out/STOP").exists())
                for action in ("start", "reconcile"):
                    body = {"request_id": f"{action}-{kind}-request"}
                    if action == "start":
                        body["confirm_real_orders"] = manifest["source"]["source_sha256"]
                    status, response = serve.command(self.fixture.file, action, "original", body,
                                                     binding=self.fixture.binding)
                    self.assertEqual(status, 503, response)
                    self.assertEqual(response["error"]["code"], "LIVE_RELEASE_UNAVAILABLE")
        self.assertFalse(any(row["event"] == "launch_requested" for row in state.events(directory / "lifecycle.jsonl")))

    def test_unbound_web_command_and_missing_mount_fail_without_creating_credentials(self):
        # Uses the production fixed path, no injection or real keys. A genuinely installed
        # host runs these negative cases in its isolated service-container fixture instead.
        if Path("/var/lib/trade-release/live-root").exists():
            self.skipTest("this host has an installation; run missing-mount case in isolated container")
        result = subprocess.run([sys.executable, "-m", "cli.main", "live", "web-command", "--configuration",
                                 str(self.fixture.file), "--action", "credential_save"],
                                input=json.dumps({"request_id": "unbound-save", "environment": "live", "api_key": "fake", "api_secret": "fake"}),
                                capture_output=True, text=True, check=False)
        response = json.loads(result.stdout)
        self.assertEqual(response["status"], 503)
        self.assertFalse((self.root / "credentials").exists())

    def test_inspector_rejects_a_noninstalled_configuration_and_keeps_current_root(self):
        copy = self.work / "configuration.json"
        copy.write_bytes(self.fixture.file.read_bytes())
        self.refused(lambda: authority.inspection(copy))
        self.assertEqual(authority.inspection(self.fixture.file).root, self.root)

    def test_status_and_logs_keep_historical_observation_pure(self):
        directory, _ = prepared(self.root)
        durable_json(self.fixture.state / "router/active.json", route_config(OTHER))
        before = self.files()
        parser = cli.build_parser()
        for action in ("status", "logs"):
            args = parser.parse_args(["live", action, "--root", str(self.root), "--run-id", "original"])
            value, code = cli._dispatch(args, [])
            self.assertEqual(code, 0)
            self.assertEqual(value["run_id"], "original")
        self.assertEqual(before, self.files())
        self.assertEqual(len(state.events(directory / "lifecycle.jsonl")), 1)

    def test_root_replacement_cannot_move_original_lock_away_from_unresolved_custody(self):
        old, _ = prepared(self.root, "old-owner")
        prepared(self.root)
        state.write_new(old / "out/armed.json", b"{}")
        state.append(old / "lifecycle.jsonl", "launch_requested", "old-owner", mode="run", container="old-runner",
                     credentials_path="/fake-never-read")
        state.append(self.root / "account.jsonl", "reserved", "old-owner")
        retained_account = (self.root / "account.jsonl").read_bytes()
        start = lambda: launch(self.root, "original", Path("/fake-never-read"), "run", scope=self.scope)
        # Real custody folding refuses even without a currently discoverable container. The credential
        # version is not under test here (test_credentials).
        with patch.object(runs, "_credentials"), \
                patch.object(runs, "inspect_runner", return_value=None):
            self.refused(start, "LIVE_ACCOUNT_OWNED")
        retained_files = {path.relative_to(self.root): path.read_bytes()
                          for path in self.root.rglob("*") if path.is_file() and path.name != "account.lock"}
        previous = self.work / "original-custody"
        original_root, original_lock = self.root.stat(), (self.root / "account.lock").stat()
        self.root.rename(previous)
        self.root.mkdir(mode=0o700)
        (previous / "account.lock").rename(self.root / "account.lock")
        prepared(self.root)
        # The locked launch and its admission are real; only forbidden external effects are replaced.
        with patch.object(runs, "_credentials", side_effect=AssertionError("key read")) as keys, \
                patch.object(runs, "_network", side_effect=AssertionError("network effect")) as network, \
                patch.object(host_runtime, "docker", side_effect=AssertionError("Docker effect")) as docker, \
                patch.object(runs.key, "require_limits", side_effect=AssertionError("venue connection")) as venue:
            self.refused(start)
        for effect in (keys, network, docker, venue):
            effect.assert_not_called()
        current_root, current_lock = self.root.stat(), (self.root / "account.lock").stat()
        self.assertNotEqual((original_root.st_dev, original_root.st_ino), (current_root.st_dev, current_root.st_ino))
        self.assertEqual((original_lock.st_dev, original_lock.st_ino), (current_lock.st_dev, current_lock.st_ino))
        self.assertEqual(runs.active_run(previous), "old-owner")
        self.assertIsNone(runs.active_run(self.root))
        self.assertFalse((self.root / "account.jsonl").exists())
        self.assertEqual((previous / "account.jsonl").read_bytes(), retained_account)
        self.assertEqual(retained_files, {path.relative_to(previous): path.read_bytes()
                                         for path in previous.rglob("*") if path.is_file()})
        self.assertEqual([row["event"] for row in runs.host_events(self.root / "runs/original")], ["prepared"])
