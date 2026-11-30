"""live.wallet_replay (user 2026-11-29, "Keep gates, add buttons"): the serving control's replays at a wallet, asked
by the page and read by preparation. No Docker, no ledger: the replay and the sealed run it re-scales are stood in."""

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

    def replay(self, config, research_at, trial_id, balance):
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

    def test_a_sealed_run_with_a_lifecycle_bundle_reads_it_from_the_research_ledger(self):
        from contextlib import nullcontext
        from pathlib import Path
        import tempfile
        from ledger import db, metrics, strategies
        from live import daily, state
        from replay import entry
        profile, root = object(), Path(tempfile.mkdtemp())
        with patch.object(state, "read", lambda path: {}), patch.object(db.LedgerProfile, "from_json", lambda v: profile), \
                patch.object(state, "existing", nullcontext), patch.object(state, "lock", lambda path: nullcontext()), \
                patch.object(daily, "working", lambda *_: nullcontext(root)), \
                patch.object(db, "read_as_of", lambda *_: nullcontext(None)), \
                patch.object(metrics, "load_run", lambda *_: {"trial": {"source_sha256": "a"}}), \
                patch.object(strategies, "candidate_by_sha", lambda *_: {"source": b"x", "entry_class": "S"}), \
                patch.object(wallet_replay, "runner_argv",
                             lambda *_: ({"market_day": "2026-01-01"}, ["--lifecycle-bundle", "lifecycle-2026-01-01"])), \
                patch.object(entry, "replay_unrecorded", side_effect=RuntimeError) as replayed:
            with self.assertRaises(RuntimeError):
                wallet_replay.replay_one(root, root / "p.json", root, "c" * 32, 7, "1000", "image")
        self.assertIs(replayed.call_args.kwargs["research"], profile)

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
        with patch.object(control, "candidate", return_value=head), \
                patch.object(evidence, "request", return_value={"state": "missing", "replays": [], "tolerance": "0.1"}):
            self.assertEqual(refused(serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT/wallet/250",
                                     evidence=evidence, start=True, error=LiveRefusal).code, "LIVE_RECORD_UNAVAILABLE")
            self.assertEqual(refused(serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT/wallet/250",
                                     evidence=evidence, replays=self.replays, error=LiveRefusal).code, "LIVE_CONFIG",
                             "a GET starts no replay")
            self.assertRaises(LiveRefusal, serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT",
                              evidence=evidence, replays=self.replays, start=True)
            self.assertEqual(self.replays.view(KEY), [])
            found = serve.read(self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT/wallet/250.5",
                               evidence=evidence, replays=self.replays, start=True)
            self.assertEqual((found["state"], [item["state"] for item in found["wallet_replays"]]), ("missing", ["replaying"]))
            self.settle()
            found = serve.read(self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT", evidence=evidence,
                               replays=self.replays)
        self.assertEqual((found["state"], found["replays"]), ("found", [{"trial_id": 7, "starting_balance_usdt": "250.5"}]))
        self.assertEqual(found["source_sha256"], "a" * 64)
        for path in ("/wallet/0.001", "/wallet/-1", "/wallet/1e5"):
            with self.subTest(path=path):
                self.assertRaises(LiveRefusal, serve.read, self.config, "/api/live/candidates/rsi/4/evidence/3/BTCUSDT"
                                  + path, evidence=evidence, replays=self.replays, start=True)


if __name__ == "__main__":
    unittest.main()
