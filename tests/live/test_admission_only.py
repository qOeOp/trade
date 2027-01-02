"""A workstation's research-only Live control (deploy/compose.yaml `live`; docs/plans/remote-execution-ssh-20261220.zh.md
§4): its snapshot is its own directory's, it reads a run's material for the IDE's remote Live, and it takes no
account action."""

from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from deploy import live_configuration as installed
from live import authority, control, reconcile, serve, state, wallet_replay
from shared.errors import Refusal
from tests.live.authority_fixture import ask, serve_control

RUNTIME = "ghcr.io/qoeop/trade-runtime@sha256:" + "b" * 64


def snapshot(directory: Path, **changes) -> Path:
    file = directory / "configuration.json"
    value = {"format": installed.ADMISSION, "root": str(directory / "root"),
             "research_ledger": str(directory / installed.READER), "market_root": str(directory / "market"),
             "runtime": RUNTIME, "socket": str(directory / "socket/control.sock"),
             "machines": str(directory / "remote"), **changes}
    file.write_text(json.dumps(value))
    return file


class AdmissionOnlyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="la-", dir="/tmp")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.file = snapshot(self.directory)
        self.enterContext(patch.dict(os.environ, TMPDIR=str(self.directory / "tmp")))  # its own, not this host's
        serve.admission_root(self.file)
        self.scope = authority.from_file(self.file, None)
        self.config = self.scope.config

    def test_its_snapshot_is_its_own_directorys_and_never_a_release_states(self):
        self.assertIsInstance(self.scope, authority.Admission)
        self.assertTrue(self.config.admission_only)
        self.assertFalse(self.config.execution_only)
        for name in ("root", "tmp"):
            self.assertEqual(stat.S_IMODE((self.directory / name).stat().st_mode), 0o700, name)
        (self.directory / "exports/market-export-x").mkdir(parents=True)  # left when the service ended (#6550)
        with patch.dict(os.environ, TRADE_EXPORTS=str(self.directory / "exports")):
            serve.admission_root(self.file)  # again at every start: the lock it made stays
        self.assertTrue((self.directory / "root/account.lock").is_file())
        self.assertFalse((self.directory / "exports").exists())
        for changes in ({"research_ledger": str(self.directory / "other.json")}, {"extra": 1},
                        {"runtime": "ghcr.io/qoeop/trade-runtime:latest"},
                        {"root": str(installed.RELEASE_STATE / "live-root")}, {"socket": "relative.sock"}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                installed.admission_snapshot(snapshot(self.directory, **changes))

    def test_every_account_action_is_refused_before_anything_is_asked(self):
        before = sorted((self.directory / "root").rglob("*"))
        for action, target, body in (
                ("prepare", None, {"request_id": "prepare-one-x", "run_id": "r"}),
                ("start", "r", {"request_id": "start-one-xx", "confirm_real_orders": "a" * 64}),
                ("stop", "r", {"request_id": "stop-one-xxx"}),
                ("credential_save", None, {"request_id": "save-one-xxx", "environment": "demo", "api_key": "k",
                                           "api_secret": "s"}),
                ("notify_remove", None, {})):
            with self.subTest(action=action):
                status, answer = control.execute(self.config, action, target, body)
                self.assertEqual((status, answer["error"]["code"]), (403, "LIVE_ADMISSION_ONLY"))
        self.assertEqual(sorted((self.directory / "root").rglob("*")), before)
        listing = control.listing(self.config)
        self.assertEqual((listing["write_enabled"], listing["write_reason"]), (False, "LIVE_ADMISSION_ONLY"))
        with self.assertRaises(Exception) as refused:
            self.scope.admit_locked(self.config.root)
        self.assertEqual(refused.exception.code, "LIVE_RELEASE_UNAVAILABLE")

    def test_material_is_read_at_the_research_head_on_its_own_image(self):
        calls = {}

        @contextmanager
        def head(profile):
            yield type("Reader", (), {"resolved_commit": "c" * 32})()

        def build(*args):
            calls["build"] = args
            return {"format": "material"}
        with ExitStack() as stack:
            for target, name, value in ((control, "_profile", lambda config: "profile"),
                                        (control.db, "read_as_of", head),
                                        (control.dossier, "candidate", lambda *a: {"strategy_id": "s"}),
                                        (control, "_universe", lambda config, symbols: b'{"u": 1}'),
                                        (control.wallet_replay, "ask", lambda config, *asked: asked),
                                        (control.admission, "describe", lambda symbols: ["describe"]),
                                        (control.dossier, "build", build)):
                stack.enter_context(patch.object(target, name, value))
            image = stack.enter_context(patch("runtime.image.resolve", return_value={"image_ref": RUNTIME}))
            stack.enter_context(patch("runtime.image.inspect_runtime", return_value={"code": 1}))
            main_build = stack.enter_context(patch("runtime.image.require_main_build"))
            status, answer = control.execute(self.config, "material", "s@2", {"symbols": ["BTCUSDT"], "leverage": "3"})
            self.assertEqual((status, answer["data"]), (200, {"format": "material"}))
            self.assertEqual(image.call_args.args, (RUNTIME,))
            main_build.assert_called_once_with({"image_ref": RUNTIME}, {"code": 1}, execution=True)
            self.assertEqual(calls["build"][1:8], ("c" * 32, {"strategy_id": "s"}, ["BTCUSDT"], {"u": 1}, RUNTIME,
                                                   ({"image_ref": RUNTIME}, {"code": 1}, ["describe"]), "3"))
            self.assertEqual(calls["build"][9]("0" * 64, ["BTCUSDT"]), ("s@2", "0" * 64, ["BTCUSDT"], "3"))
            for body in ({"symbols": ["BTCUSDT"], "leverage": "0"}, {"symbols": ["BTCUSDT"]},
                         {"symbols": [], "leverage": "3"}, {"symbols": ["BTCUSDT"], "leverage": "3", "x": 1}):
                with self.subTest(body=body):
                    self.assertEqual(control.execute(self.config, "material", "s@2", body)[0], 400)

    def test_a_read_that_fails_without_a_refusal_says_live_cannot_read_now(self):
        for failed, code in ((RuntimeError("ledger gone"), "LIVE_RECORD_UNAVAILABLE"),
                             (Refusal("RUNTIME_UNAVAILABLE", "the docker client could not run"), "LIVE_DOCKER_UNAVAILABLE"),  # #7052
                             (Refusal("RUNTIME_UNAVAILABLE", "git", ("origin/main",)), "LIVE_RECORD_UNAVAILABLE"),
                             (Refusal("LEDGER_UNAVAILABLE", "no answer"), "LIVE_RECORD_UNAVAILABLE")):
            with self.subTest(code=code), patch.object(control, "material", side_effect=failed):
                status, answer = control.execute(self.config, "material", "s@2", {"symbols": ["BTCUSDT"], "leverage": "3"})
                self.assertEqual((status, answer["error"]["code"]), (503, code))

    def test_only_a_research_only_control_reads_material(self):
        other = snapshot(self.directory, format=installed.LOCAL)
        with patch.object(control, "material", side_effect=AssertionError("read")):
            config = control.configuration.parse({**json.loads(other.read_text()), "format": installed.LOCAL})
            status, answer = control.execute(config, "material", "s@2", {"symbols": ["BTCUSDT"], "leverage": "3"})
        self.assertEqual((status, answer["error"]["code"]), (400, "LIVE_CONFIG"))

    def test_its_socket_is_its_users_group_and_material_has_its_own_route(self):
        serve_control(self, self.config, self.file, serve.background(self.config))
        self.assertEqual(stat.S_IMODE(self.config.socket.stat().st_mode), 0o660)
        seen = []
        with patch.object(serve, "command", side_effect=lambda *a, **k: seen.append(a[1:4]) or (200, {"ok": True})):
            self.assertEqual(ask(self, self.config, "GET", "/api/live/candidates/s/2/material/3/BTCUSDT,ETHUSDT")[0], 200)
        self.assertEqual(seen, [("material", "s@2", {"symbols": ["BTCUSDT", "ETHUSDT"], "leverage": "3"})])

    def test_replays_and_comparisons_run_as_its_own_processes(self):
        """Not in the control, which an OOM would take with them (#4840), nor in a container of its own image, which
        its docker-api admits none of; a replay's stages are named as Paper's containers."""
        done = type("Done", (), {"returncode": 0, "stdout": json.dumps({"trial_id": 7, "status": "passed"}),
                                 "stderr": ""})()
        with patch.object(wallet_replay.daily.subprocess, "run", return_value=done) as run, \
                patch.object(wallet_replay.daily, "child", side_effect=AssertionError("container")):
            wallet_replay.launch(self.config, "c" * 32, 7, ("BTCUSDT",), "1000", local=True)
            argv = run.call_args.args[0]
            self.assertEqual(argv[1:6], ["-m", "cli.main", "live", "wallet-replay", "--root"])
            self.assertEqual(argv[-2:], ["--stages", f"trade-paper-live-wallet-{state.root_key(self.config.root)}"])
            done.stdout = json.dumps({"paper_id": 4})
            reconcile.launch(self.config, 4, local=True)
            self.assertEqual(run.call_args.args[0][3:5], ["live", "paper-compare"])

if __name__ == "__main__":
    unittest.main()
