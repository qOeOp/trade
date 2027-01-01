"""The drawdown brake and cash floor (engine.live_brake), without a venue or a native node."""

import copy
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock
import urllib.error

from engine import binance_ban, live, live_brake, live_observation, live_venue
from engine.live_settlement import Settlement
from engine.live_errors import LiveRefusal
from tests.engine.test_live_gate import manifest
from tests.engine.test_live_venue import ERROR_ANSWER, answering_200, fixture


class BrakeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # A limit another test of this process was answered would hold the sooner read (#6929).
        limits = mock.patch.multiple(binance_ban, _ends={}, _bans={}, _limited={})
        limits.start()
        self.addCleanup(limits.stop)
        self.output = Path(self.temp.name)
        self.snapshot, _ = fixture()
        self.session = live.Session(manifest(self.snapshot["credential_binding"]), self.output, "run",
                                    account_verified=True)
        self.session.node = mock.Mock()

    def read(self, wallet, unrealized="0"):
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["account"]["assets"][0].update(walletBalance=wallet, unrealizedProfit=unrealized)
        return snapshot

    def events(self, name):
        return [row for row in map(json.loads, (self.output / "events.jsonl").read_text().splitlines())
                if row["event"] == name]

    def test_the_cash_floor_is_85_percent_of_the_wallet_at_the_first_arming(self):
        live_brake.arm(self.session, self.read("117.65", "-3"))
        self.assertEqual(self.session.brake.budget, Decimal("100.00"))  # 99.9525 would round up: down to the cent
        self.assertEqual(self.session.brake.peak, Decimal("114.65"))
        for wallet, code in (("0", "LIVE_FUNDS"), ("-1", "LIVE_FUNDS"), ("NaN", "LIVE_ACCOUNT_RESPONSE")):
            with self.subTest(wallet=wallet), self.assertRaises(LiveRefusal) as caught:
                live_brake.budget(self.read(wallet))
            self.assertEqual(caught.exception.code, code)

    def test_a_start_again_keeps_the_first_cash_floor_and_the_highest_equity(self):
        (self.output / "preflight-1.json").write_text(json.dumps(self.read("100")))
        (self.output / "armed.json").write_text(json.dumps({"run_id": "gate", "observed_ns": 1,
                                                            "observation": "preflight-1.json"}))
        self.session.event("equity_peak", equity="130", observed_ns=2)
        self.session.event("equity_peak", equity="125", observed_ns=3)  # not the highest: a later start ignores it
        resumed = live.Session(self.session.manifest, self.output, "run")
        live_brake.resume(resumed, self.output)
        self.assertEqual((resumed.brake.budget, resumed.brake.peak), (Decimal("85.00"), Decimal("130")))
        live_brake.observe(resumed, self.read("110.51"), 0.0)
        self.assertFalse(resumed.stopping)
        live_brake.observe(resumed, self.read("110.50"), 0.0)  # 15% below 130
        self.assertTrue(resumed.stopping)

    def test_a_damaged_journal_neither_restarts_the_run_nor_sets_its_peak(self):
        (self.output / "preflight-1.json").write_text(json.dumps(self.read("100")))
        (self.output / "armed.json").write_text(json.dumps({"run_id": "gate", "observed_ns": 1,
                                                            "observation": "preflight-1.json"}))
        self.session.event("preflight", mode="run")
        self.session.event("equity_peak", equity="130", observed_ns=2)
        self.assertTrue(live.resumable(self.output))
        intact = (self.output / "events.jsonl").read_text()
        for damage in ("{not json\n", "[]\n"):
            with self.subTest(damage=damage):
                (self.output / "events.jsonl").write_text(intact + damage)
                self.assertFalse(live.resumable(self.output))
                self.assertFalse(live.warmup_retry(self.output))
                with self.assertRaises(ValueError):
                    live_brake.resume(live.Session(self.session.manifest, self.output, "run"), self.output)

    def test_a_tighter_brake_stops_sooner(self):
        live_brake.arm(self.session, self.read("100"))
        self.session.manifest["config"]["drawdown_brake"] = "0.05"
        live_brake.observe(self.session, self.read("100", "-5"), 0.0)
        self.assertEqual([row["reason"] for row in self.events("stopping")], ["drawdown"])

    def test_a_failed_read_is_sent_again_after_5_seconds_and_a_position_unread_for_a_minute_fails_the_run(self):
        live_brake.arm(self.session, self.read("100"))
        with mock.patch.object(live_observation, "observe_account", return_value=object()) as observe, \
                mock.patch.object(live_observation, "observed_account", side_effect=LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "x")):
            for now in (0, 1, 5, 6, 7, 11, 12, 13, 17, 18):
                live_brake.tick(self.session, True, now)
            self.assertEqual(observe.call_count, 4)  # each failed read is only that read lost
            self.assertFalse(self.session.stopping)
            live_brake.tick(self.session, False, 70)  # flat: nothing to protect
            self.assertFalse(self.session.stopping)
            live_brake.tick(self.session, True, 70)
        self.assertTrue(self.session.stopping)
        self.assertTrue(self.session.failed)
        self.assertEqual([row["reason"] for row in self.events("stopping")], ["drawdown_unverified"])

    def test_an_outage_of_forty_seconds_whose_reads_fail_at_once_does_not_become_a_minute_unread(self):
        """#6929: the reads' turns before and after it do not add up to one, whenever it begins; an outage of a minute still does."""
        for seconds, ends in ((40, False), (61, True)):
            for phase in range(64):
                start, clock = 100 + phase / 4, 0.0
                session = mock.Mock(stopping=False, brake=live_brake.Brake(peak=Decimal(1)), manifest=self.session.manifest)

                def observed(*_):
                    if start <= session.brake.last_read < start + seconds:
                        raise LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "x")
                    return self.read("1")
                with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                        mock.patch.object(live_observation, "observed_account", side_effect=observed):
                    while clock < start + seconds + 20 and not session.begin_stop.called:
                        live_brake.tick(session, True, clock)
                        clock += 1.05  # a tick comes a little late
                self.assertEqual(session.begin_stop.called, ends, (seconds, phase))

    def test_a_read_that_fails_late_is_not_sent_later_than_in_its_turn(self):
        live_brake.arm(self.session, self.read("100"))
        with mock.patch.object(live_observation, "observe_account", return_value=object()) as observe, \
                mock.patch.object(live_observation, "observed_account", side_effect=[None, LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "x")]):
            for now in (0, 1, 13, 15):
                live_brake.tick(self.session, True, now)
        self.assertEqual(observe.call_count, 2)

    def test_a_read_binance_limited_waits_its_turn(self):
        """#6929: an IP that asks sooner gets a longer ban. Each case is the product's own read over one HTTP answer."""
        for status, headers, soon in ((503, {}, True), (503, {"Retry-After": "1"}, False), (429, {}, False), (429, {"Retry-After": "0"}, False),
                                      (429, {"Retry-After": "30"}, False), (418, {}, False), (403, {}, False)):
            with self.subTest(status=status, headers=headers), mock.patch.object(live_venue, "READ_ATTEMPTS", 1), \
                    mock.patch.multiple(binance_ban, _ends={}, _bans={}, _limited={}):
                self.session.brake, self.session.account_reader = live_brake.Brake(), answering_200()

                def refuse(request, timeout, status=status, headers=headers):
                    raise urllib.error.HTTPError(request.full_url, status, "x", headers, io.BytesIO(b""))
                self.session.account_reader.opener.open = refuse
                start = float(int(time.monotonic()))  # a fraction can round fifteen seconds down
                live_brake.tick(self.session, True, start)
                self.session.brake.observation.result.exception(timeout=5)
                live_brake.tick(self.session, True, start + 1)
                self.assertIsNone(self.session.brake.observation)
                for second in range(2, 16):
                    live_brake.tick(self.session, True, start + second)
                    if self.session.brake.observation:
                        break
                self.assertEqual(second, 6 if soon else 15)
                self.session.brake.observation.result.exception(timeout=5)

    def test_an_answer_of_the_wrong_shape_is_a_refused_read_and_only_that_read_is_lost(self):
        """20261114-29: HTTP 200 without the venue's time, read here for the signed requests' timestamp."""
        live_brake.arm(self.session, self.read("100"))
        self.session.account_reader = answering_200(server_time=ERROR_ANSWER)
        live_brake.tick(self.session, True, 0)
        self.assertEqual(self.session.brake.observation.result.exception(timeout=2).code, "LIVE_ACCOUNT_RESPONSE")
        live_brake.tick(self.session, True, 1)
        self.assertIsNone(self.session.brake.observation)
        self.assertFalse(self.session.stopping)

    def test_a_completed_read_is_judged_and_the_next_one_waits_its_turn(self):
        live_brake.arm(self.session, self.read("100"))
        with mock.patch.object(live_observation, "observe_account", return_value=object()) as observe, \
                mock.patch.object(live_observation, "observed_account", return_value=self.read("100", "-15")):
            live_brake.tick(self.session, True, 0)
            live_brake.tick(self.session, True, 1)
        self.assertEqual(observe.call_count, 1)
        self.assertTrue(self.session.stopping)
        self.assertFalse(self.session.failed)


class ClockTests(unittest.TestCase):
    def test_an_entry_and_a_comparison_read_the_venues_time_and_the_other_reads_do_not(self):
        reader = mock.Mock()
        reader.snapshot.side_effect = lambda symbols, fees: {}
        reader.wallet.side_effect = dict
        reader.clock.return_value = ["sample"]
        for purpose, clocked in (("entry", True), ("compare", True), ("brake", False), ("connected", False)):
            with self.subTest(purpose):
                reader.clock.reset_mock(), reader.snapshot.reset_mock()
                session = SimpleNamespace(account_reader=reader, mode="run", manifest={"symbols": ["BTCUSDT"], "config": {"environment": "live"}},
                                          settlement=Settlement())
                result = live_observation.observe_account(session, purpose).result.result(timeout=2)
                self.assertEqual(reader.clock.called, clocked)
                self.assertEqual("clock" in result, clocked)
                self.assertEqual(reader.snapshot.called, purpose != "brake")  # the brake reads the wallet alone (#3982)
                if purpose != "brake":  # each contract's commission: a connected start's read alone (#4225)
                    self.assertEqual(reader.snapshot.call_args.kwargs, {"fees": purpose == "connected"})
        for mode in ("held", "finish", "reconcile"):  # trades nothing (#6735)
            session.mode = mode
            live_observation.observe_account(session, "connected").result.result(timeout=2)
            self.assertEqual(reader.snapshot.call_args.kwargs, {"fees": False})
