"""live.wallet_replay (user 2026-11-29, "Keep gates, add buttons"): the serving control's replays at a wallet, asked
by the page and read by preparation. No Docker, no ledger: the replay and the sealed run it re-scales are stood in."""

import dataclasses
import json
import threading
import unittest
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import configuration, control, serve, wallet_replay
from tests.helpers import refused

KEY = ("a" * 64, ("BTCUSDT",), "3")


class WalletReplayTests(unittest.TestCase):
    def setUp(self):
        self.done = threading.Event()
        self.result = {"trial_id": 7, "status": "passed", "problems": [], "headline": {"annual_return": 0.2},
                       "market_day": "2026-11-01"}
        self.replays = wallet_replay.WalletReplays(replay=self.replay, choose=lambda *_: 7)
        self.config = configuration.Configuration.__new__(configuration.Configuration)

    def replay(self, config, research_at, trial_id, symbols, balance):
        self.assertEqual(symbols, KEY[1], "on Live's contracts")
        self.done.wait(5)
        if isinstance(self.result, Exception):
            raise self.result
        return {**self.result, "starting_balance_usdt": balance}

    def settle(self):
        self.done.set()
        for _ in range(500):
            if not any(item["state"] == "replaying" for item in self.replays.view(KEY)):
                return
            threading.Event().wait(0.01)

    def test_one_replays_at_a_time_and_a_passed_one_backs_its_balance(self):
        started = self.replays.start(self.config, "c" * 32, KEY, "250.50")
        self.assertEqual([(item["trial_id"], item["starting_balance_usdt"], item["state"]) for item in started],
                         [(7, "250.5", "replaying")])
        self.assertEqual(self.replays.start(self.config, "c" * 32, KEY, "250.5"), started, "asked again: no second")
        self.assertEqual(refused(self.replays.start, self.config, "c" * 32, KEY, "300", error=LiveRefusal).code,
                         "LIVE_REPLAY_BUSY")
        self.settle()
        self.assertEqual([(item["trial_id"], item["starting_balance_usdt"], item["state"]) for item in self.replays.view(KEY)],
                         [(7, "250.5", "passed")])
        self.assertEqual(self.replays.view(KEY)[0]["headline"], {"annual_return": 0.2})

    def test_an_invalid_or_failed_replay_is_kept_and_backs_nothing(self):
        self.result = {**self.result, "status": "invalid", "problems": [{"code": "AUDIT_FAILED"}]}
        self.replays.start(self.config, "c" * 32, KEY, "250")
        self.settle()
        self.done.clear()
        self.result = RuntimeError("the replay container exited 1: boom")
        self.replays.start(self.config, "c" * 32, KEY, "260")
        self.settle()
        self.assertEqual([(item["state"], item["problems"], item["reason"]) for item in self.replays.view(KEY)],
                         [("invalid", [{"code": "AUDIT_FAILED"}], None),
                          ("failed", [], "the replay container exited 1: boom")])
        self.done.clear()
        self.replays.start(self.config, "c" * 32, KEY, "250")  # an invalid one may be asked again
        self.assertEqual(self.replays.view(KEY)[-1]["state"], "replaying")
        self.settle()

    def test_no_sealed_run_to_rescale_and_bad_balances_are_refused(self):
        replays = wallet_replay.WalletReplays(replay=self.replay, choose=lambda *_: None)
        self.assertEqual(refused(replays.start, self.config, "c" * 32, KEY, "250", error=LiveRefusal).code,
                         "LIVE_REPLAY_BASE_MISSING")
        self.assertEqual(replays.view(KEY), [])
        for text in ("0", "-1", "1.001", "nan", "1e13", "abc"):
            self.assertEqual(refused(wallet_replay.balance, text, error=LiveRefusal).code, "LIVE_CONFIG", text)
        self.assertEqual(wallet_replay.balance("100.10"), "100.1")

    def test_the_same_ask_while_the_sealed_run_is_read_is_no_second_replay(self):
        reading, answered = threading.Event(), []
        def choose(*_):
            reading.set()
            self.done.wait(5)
            return 7
        replays = wallet_replay.WalletReplays(replay=self.replay, choose=choose)
        first = threading.Thread(target=lambda: answered.append(replays.start(self.config, "c" * 32, KEY, "250")))
        first.start()
        reading.wait(5)
        self.assertEqual(replays.start(self.config, "c" * 32, KEY, "250"), [], "not LIVE_REPLAY_BUSY")
        self.done.set()
        first.join(5)
        self.assertEqual(len(replays.view(KEY)), 1)

    def replay_one(self, root, events, judged=lambda *_: {}):
        from contextlib import nullcontext
        from ledger import db, sealed_runs, strategies
        from live import daily, state
        from replay import seams, unrecorded
        profile = object()

        def replayed(given, output):
            events.append(("replay", given.name))
            raise RuntimeError
        stops = dataclasses.replace(seams.DEFAULT, stop=lambda name: events.append(("stop", name)))
        with patch.object(state, "read", lambda path: {}), patch.object(db.LedgerProfile, "from_json", lambda v: profile), \
                patch.object(state, "existing", nullcontext), \
                patch.object(state, "lock", lambda path: (events.append(("lock", path.name)), nullcontext())[1]), \
                patch.object(daily, "working", lambda *_: nullcontext(root)), \
                patch.object(db, "read_as_of", lambda *_: nullcontext(None)), \
                patch.object(sealed_runs, "load_run", lambda *_: {"trial": {"source_sha256": "a"}}), \
                patch.object(strategies, "candidate_by_sha", lambda *_: {"source": b"x", "entry_class": "S"}), \
                patch.object(wallet_replay.admission, "unfalsified", judged), \
                patch.object(wallet_replay, "runner_argv",
                             lambda *_: ["--symbols", "AUSDT", "BUSDT"]), \
                patch("market.files.open_market"), patch("market.files.resolve_day", return_value="2026-12-26"), \
                patch.object(seams, "current", stops), \
                patch.object(unrecorded, "replay_unrecorded", side_effect=replayed) as replay:
            with self.assertRaises((RuntimeError, LiveRefusal)):
                wallet_replay.replay_one(root, root / "p.json", root, "c" * 32, 7, ["AUSDT", "BUSDT"], "1000", "image")
        return profile, replay

    def test_the_market_is_read_at_its_latest_day_as_lives_terms_are(self):
        """A contract listed since the sealed run is unknown at that run's own market day (#6508)."""
        from pathlib import Path
        import tempfile
        _, replayed = self.replay_one(Path(tempfile.mkdtemp()), [])
        given = replayed.call_args.args[0]
        self.assertEqual((given.at, given.market.get("name")), ("2026-12-26", "live"))  # the export reads its name (#5026)
        from registration import seams
        seams.Market(given.market)

    def test_a_candidate_its_closing_test_did_not_pass_is_not_replayed(self):
        """#6508: only a candidate judged passing, read before the replay reads any window."""
        from pathlib import Path
        import tempfile
        for code in ("LIVE_CANDIDATE_FALSIFIED", "LIVE_HISTORY_UNDECIDED"):
            asked = []
            def judged(profile, research_at, source_sha256, market_root, code=code, asked=asked):
                asked.append((research_at, source_sha256))
                raise LiveRefusal(code, "not passed")
            _, replayed = self.replay_one(Path(tempfile.mkdtemp()), [], judged)
            replayed.assert_not_called()
            self.assertEqual(asked, [("c" * 32, "a")], "the sealed run's own source at the research commit")

    def test_a_replay_at_the_wallet_limits_its_stages_as_a_research_replay_of_its_contracts(self):
        from contextlib import nullcontext
        from datetime import UTC, datetime
        from pathlib import Path
        import tempfile
        from ledger import db, sealed_runs, strategies
        from live import daily, state
        from dataclasses import replace
        from crosscheck import rerun
        from replay import seams as replay_seams, unrecorded
        root = Path(tempfile.mkdtemp())
        window = {"input_start": datetime(2026, 1, 1, tzinfo=UTC), "trade_end": datetime(2026, 3, 1, tzinfo=UTC)}
        stored = {"trial": {"source_sha256": "a", **window}, "run": {"fingerprints": {"fills": {"rows": 40}}}}
        with patch.object(state, "read", lambda path: {}), patch.object(db.LedgerProfile, "from_json", lambda v: None), \
                patch.object(state, "existing", nullcontext), patch.object(state, "lock", lambda path: nullcontext()), \
                patch.object(daily, "working", lambda *_: nullcontext(root)), \
                patch.object(db, "read_as_of", lambda *_: nullcontext(None)), \
                patch.object(sealed_runs, "load_run", lambda *_: stored), \
                patch.object(strategies, "candidate_by_sha", lambda *_: {"source": b"x", "entry_class": "S"}), \
                patch.object(wallet_replay.admission, "unfalsified", lambda *_: {}), \
                patch.object(wallet_replay, "runner_argv", lambda *_: ["--symbols", "AUSDT", "BUSDT", "--leverage", "3"]), \
                patch("market.files.open_market"), patch("market.files.resolve_day", return_value="2026-12-26"), \
                patch.object(replay_seams, "current", replace(replay_seams.DEFAULT, stop=lambda name: None)), \
                patch.object(unrecorded, "replay_unrecorded", side_effect=RuntimeError) as replayed:
            with self.assertRaises(RuntimeError):
                wallet_replay.replay_one(root, root / "p.json", root, "c" * 32, 7, ["AUSDT", "BUSDT"], "1000", "image")
        # Live's two contracts with the sealed run's 40 fills, not the workstation's 16 GiB (#4929).
        self.assertEqual(replayed.call_args.args[0].memory, rerun.stage_memory(2, 40))

    def test_under_its_lock_a_root_removes_its_own_leftover_stages_and_no_other_roots(self):
        from pathlib import Path
        import tempfile
        first, second = [], []
        self.replay_one(Path(tempfile.mkdtemp()), first)
        self.replay_one(Path(tempfile.mkdtemp()), second)
        name = first[-1][1]
        self.assertEqual(first, [("lock", wallet_replay.LOCK), ("stop", f"{name}-native"), ("stop", f"{name}-audit"),
                                 ("replay", name)])
        self.assertNotEqual(second[-1][1], name)  # Docker names are global to the host
        self.assertEqual(wallet_replay.stage_name(Path("live")), wallet_replay.stage_name(Path("live").absolute()))

    def test_launch_runs_the_cli_command_in_a_child_container_and_reads_only_its_own_run(self):
        from pathlib import Path
        import subprocess
        from cli import live_commands, main
        from live import daily
        config = configuration.Configuration(root=Path("/r"), socket=Path("/s"), research_ledger=Path("/l/research.json"),
                                             runtime="image@sha256:" + "0" * 64, market_root=Path("/m"))
        def finished(code, stdout="", stderr=""):
            return subprocess.CompletedProcess(["docker"], code, stdout=stdout, stderr=stderr)
        result = {"trial_id": 7, "starting_balance_usdt": "250.5", "status": "passed", "problems": []}
        with patch.object(daily, "child", return_value=finished(0, json.dumps(result))) as child:
            self.assertEqual(wallet_replay.launch(config, "c" * 32, 7, ("BTCUSDT", "ETHUSDT"), "250.5"), result)
        prefix, argv = child.call_args.args
        self.assertEqual(prefix, "trade-live-wallet")
        args = main.build_parser().parse_args(argv)
        self.assertIs(args.run, live_commands.live_wallet_replay)
        self.assertEqual((args.root, args.research_ledger, args.market_root, args.research_at, args.trial_id,
                          args.symbols, args.balance, args.runtime),
                         (Path("/r"), Path("/l/research.json"), Path("/m"), "c" * 32, 7, ["BTCUSDT", "ETHUSDT"], "250.5",
                          config.runtime))
        with patch.object(daily, "child", return_value=finished(0, json.dumps({**result, "status": "invalid"}))):
            self.assertEqual(wallet_replay.launch(config, "c" * 32, 7, ("BTCUSDT", "ETHUSDT"), "250.5")["status"], "invalid")
        refusal = '{"code": "LIVE_CONFIG", "message": "bad balance"}'
        for done, reason in ((None, "outside a container"),
                             (finished(2, json.dumps(result), "trace\n" + refusal), "exited 2: LIVE_CONFIG: bad balance"),
                             (finished(0, json.dumps({**result, "trial_id": 8})), "no result for its run"),
                             (finished(0, json.dumps({**result, "status": "failed"})), "no result for its run"),
                             (finished(0, json.dumps([result])), "no result for its run")):
            with self.subTest(reason=reason), patch.object(daily, "child", return_value=done):
                with self.assertRaises(RuntimeError) as caught:
                    wallet_replay.launch(config, "c" * 32, 7, ("BTCUSDT", "ETHUSDT"), "250.5")
                self.assertIn(reason, str(caught.exception))
        with patch.object(daily, "child", side_effect=subprocess.TimeoutExpired("docker", 1)):
            self.assertRaisesRegex(RuntimeError, "longer than 6 hours", wallet_replay.launch, config, "c" * 32, 7, ("BTCUSDT", "ETHUSDT"), "250.5")
        with patch.object(daily, "child", return_value=finished(0, "not json")):
            self.assertRaises(ValueError, wallet_replay.launch, config, "c" * 32, 7, ("BTCUSDT", "ETHUSDT"), "250.5")

    def test_preparation_reads_only_passed_replays_of_the_same_source_from_the_serving_control(self):
        answer = {"source_sha256": "a" * 64, "wallet_replays": [
            {"trial_id": 7, "starting_balance_usdt": "250", "state": "passed"},
            {"trial_id": 7, "starting_balance_usdt": "300", "state": "invalid"},
            {"trial_id": "7", "starting_balance_usdt": "310", "state": "passed"}]}
        with patch("live.reconcile.get", return_value=answer) as get:
            found = wallet_replay.ask(self.config, "rsi@4", "a" * 64, ["BTCUSDT"], "3")
        self.assertEqual(found, [{"trial_id": 7, "starting_balance_usdt": "250"}])
        self.assertEqual(get.call_args.args[1], "/api/live/candidates/rsi/4/evidence/3/BTCUSDT")
        with patch("live.reconcile.get", return_value={**answer, "source_sha256": "b" * 64}):
            self.assertEqual(wallet_replay.ask(self.config, "rsi@4", "a" * 64, ["BTCUSDT"], "3"), [], "another source")
        with patch("live.reconcile.get", side_effect=OSError):
            self.assertEqual(wallet_replay.ask(self.config, "rsi@4", "a" * 64, ["BTCUSDT"], "3"), [], "no control")

    def test_the_page_asks_a_wallet_through_the_evidence_path_and_a_passed_replay_counts_as_found(self):
        head = {"research_at": "c" * 32, "source_sha256": "a" * 64}
        evidence = control.Evidence()
        held = serve.Background(evidence=evidence, replays=self.replays)
        with patch.object(control, "_head", return_value=head), \
                patch.object(evidence, "request", return_value={"state": "missing", "replays": [], "tolerance": "0.1"}):
            self.assertEqual(refused(serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT/wallet/250",
                                     held, error=LiveRefusal).code, "LIVE_CONFIG",
                             "a GET starts no replay")
            self.assertRaises(LiveRefusal, serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT",
                              held, start=True)
            self.assertEqual(self.replays.view(KEY), [])
            found = serve.read(self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT/wallet/250.5", held, start=True)
            self.assertEqual((found["state"], [item["state"] for item in found["wallet_replays"]]), ("missing", ["replaying"]))
            self.settle()
            found = serve.read(self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT", held)
        self.assertEqual((found["state"], found["replays"]), ("found", [{"trial_id": 7, "starting_balance_usdt": "250.5"}]))
        self.assertEqual(found["source_sha256"], "a" * 64)
        for path in ("/wallet/0.001", "/wallet/-1", "/wallet/1e5"):
            with self.subTest(path=path):
                self.assertRaises(LiveRefusal, serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT"
                                  + path, held, start=True)


if __name__ == "__main__":
    unittest.main()
