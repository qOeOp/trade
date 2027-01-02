"""engine.paper without a network: the credential refusal, the replay cadence of the live feed, the strategy's
data callbacks held until the next data dispatch, when the fills their data caused are applied, the instances a run plans and the event fields
the live view draws from."""

import email.message
import functools
import hashlib
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
from contextlib import nullcontext, redirect_stdout
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from nautilus_trader.adapters.binance import BinanceBar
from nautilus_trader.common import SocketState
from nautilus_trader.model import (BarType, Currency, CustomData, FundingRateUpdate, InstrumentId, MarkPriceUpdate, Money, OrderSide, OrderStatus, OrderType, Price, Quantity,
                                   TriggerType)
from nautilus_trader.trading import Strategy

from engine import (flow, history, klines, order_rules, paper, paper_journal, paper_recorder,
                    paper_session, paper_source, protection, realtime, strategy as strategy_runtime, warmup_read, warmup_venue)
from engine.paper_account import PaperAccount
from engine.paper_redis import CacheUnavailable
from engine.cadence import Cadence
from engine.config import METRICS_RHYTHMS, MINUTE_NS, Refusal
from engine.load import DAY_NS
from crosscheck import run_journal
from tests.engine.helpers import READ_WAIT_S, open_interest, order_indexes, new_paper_session, paper_start, subscribe
from tests.helpers import refused

DAYS = 200  # a declared WARMUP 1-DAY

IID = InstrumentId.from_str("BTCUSDT-PERP.BINANCE")
VISIBLE_NS = METRICS_RHYTHMS["5-MINUTE"].visible_ns
DAY = int(datetime(2026, 10, 25, tzinfo=UTC).timestamp() * 1e9)


def mark(ts: int) -> MarkPriceUpdate:
    return MarkPriceUpdate(IID, Price.from_str("100.0"), ts, ts)


def estimate(ts: int, next_funding_ns: int | None, rate: str = "0.0001") -> FundingRateUpdate:
    return FundingRateUpdate(IID, Decimal(rate), ts, ts, None, next_funding_ns)


class HoldTests(unittest.TestCase):
    def setUp(self):
        self.now = [DAY]
        paper_start(self)
        clock = SimpleNamespace(timestamp_ns=lambda: self.now[0], set_time_alert_ns=mock.Mock(), cancel_timer=mock.Mock())
        for patch in (mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock)),
                      mock.patch.object(paper.strategy_runtime, "execution_failure"),
                      mock.patch.dict(paper.strategy_runtime.STRATEGIES, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def source(self, seen: list, name: str = "BTC"):
        class Source:
            def on_bar(self, bar):
                seen.append((name, "bar", bar.ts_init))
                if bar.ts_init == 2:
                    raise ValueError("recorded by its guard")

            def on_mark_price(self, update):
                seen.append((name, "mark", update.ts_init))

        instance = type("Held", (), {**paper_source.paper_callbacks(Source), "clock": None})()
        instance._paper_held, instance._paper_released_ns = [], 0
        instance._paper_cadence = mock.Mock(**{"setdefault.return_value.mark.return_value": True})
        paper.strategy_runtime.STRATEGIES[name] = instance
        return instance

    @staticmethod
    def bar(at: int, kind: str = "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"):
        return SimpleNamespace(bar_type=kind, ts_event=at, ts_init=at)

    def test_data_callbacks_run_at_the_next_dispatch_in_their_order_and_one_that_raises_stops_none(self):
        seen: list = []
        btc, eth = self.source(seen), self.source(seen, "ETH")
        btc.on_bar(self.bar(1))
        self.assertEqual(seen, [], "held until another data event is dispatched")
        paper_source.release_before(self.bar(1))  # the same dispatch, as another subscriber gets it
        self.assertEqual(seen, [])
        eth.on_bar(self.bar(1, "ETHUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"))
        btc.on_mark_price(SimpleNamespace(instrument_id="BTCUSDT-PERP.BINANCE", ts_init=1))
        btc.on_bar(self.bar(2))
        self.assertEqual(seen, [("BTC", "bar", 1), ("ETH", "bar", 1), ("BTC", "mark", 1)])
        recorder = paper_recorder.Recorder.__new__(paper_recorder.Recorder)
        with mock.patch.object(paper_recorder.Recorder, "marks", {}, create=True), \
                mock.patch.object(paper_recorder.Recorder, "settling", {}, create=True), \
                mock.patch.object(paper_recorder.Recorder, "cadence", {}, create=True), \
                mock.patch.object(paper_recorder.Recorder, "minute", None, create=True):
            paper_recorder.Recorder.on_mark_price(recorder, SimpleNamespace(instrument_id="X", ts_init=3, ts_event=3,
                                                                   value=None))
        btc.on_bar(self.bar(4))
        self.assertEqual(seen[3:], [("BTC", "bar", 2)], "the recorder's dispatch releases them too; one that raised "
                                                       "stops none")
        btc.on_bar(self.bar(5))
        self.assertEqual(seen[4:], [("BTC", "bar", 4)])
        btc._paper_held.clear()
        self.assertEqual((btc._paper_held, eth._paper_held), ([], []))

    def test_a_kline_held_for_its_minute_waits_for_the_fills_of_an_order_sent_on_the_minute(self):
        """engine.boundary hands a close's minute and kline together; Paper still gives the kline a later dispatch, as a
        replay's venue fills an order sent on the minute before the kline, and the next minute a dispatch after the kline
        ran, so it sees what the kline's orders caused (#5123)."""
        seen: list = []
        btc = self.source(seen)
        close, ran = 1000 * 5 * MINUTE_NS, []
        for period in ("1-MINUTE", "5-MINUTE"):  # subscribed just before the close
            subscribe(btc, f"{IID}-{period}-LAST-EXTERNAL", close - 1)
        for at, period in ((1, "5-MINUTE"), (2, "1-MINUTE"), (3, "1-MINUTE"), (4, "1-MINUTE"), (5, "1-MINUTE")):
            ended = close + (at - 2) * MINUTE_NS if at > 2 else close
            btc.on_bar(SimpleNamespace(bar_type=f"{IID}-{period}-LAST-EXTERNAL", ts_event=ended - 1_000_000,
                                       ts_init=at))
            ran.append([at for _, _, at in seen[sum(map(len, ran)):]])
        self.assertEqual(ran, [[], [], [2], [1], [3]], "the minute, then at the next dispatch its kline, then the "
                                                       "next minute")

    def test_a_klines_trades_run_a_dispatch_after_their_kline_and_never_twice(self):
        """engine.flow: handed right after its kline, held until the dispatch after the one its bar ran in, so it sees
        the fills of an order sent on the bar, as in a replay."""
        prices, got = dict.fromkeys(("open", "high", "low", "close"), "1.00"), []

        class Source:
            def on_data(self, data):
                got.append((ran[-1] if ran else None, data.data.ts_event))

        kind, close, ran = f"{IID}-5-MINUTE-LAST-EXTERNAL", 1000 * 5 * MINUTE_NS, []
        btc = type("Held", (), {**paper_source.paper_callbacks(Source), "clock": None})()
        btc._paper_held, btc._paper_released_ns, self.now[0] = [], 0, close
        strategy_runtime = paper.strategy_runtime
        strategy_runtime.STRATEGIES["BTC"] = btc
        for period in ("1-MINUTE", "5-MINUTE"):
            subscribe(btc, f"{IID}-{period}-LAST-EXTERNAL", close - 1)
        strategy_runtime.klines_of(btc)["flows"].add(kind)

        def follow(ended):
            return CustomData(flow.data_type(kind), BinanceBar.from_dict({
                "type": "BinanceBar", "bar_type": kind, **prices, "volume": "2.000", "quote_volume": "2.0", "count": 1,
                "taker_buy_base_volume": "1.000", "taker_buy_quote_volume": "1.0", "ts_event": ended - 1_000_000,
                "ts_init": ended - 1_000_000}))

        def bar(period, ended):
            btc.on_bar(SimpleNamespace(bar_type=f"{IID}-{period}-LAST-EXTERNAL", ts_event=ended - 1_000_000,
                                       ts_init=ended - 1_000_000))
        steps = [lambda: bar("5-MINUTE", close), lambda: btc.on_data(follow(close)), lambda: btc.on_data(follow(close)),
                 lambda: bar("1-MINUTE", close), *(lambda at=at: bar("1-MINUTE", close + at * MINUTE_NS) for at in range(1, 5))]
        for index, step in enumerate(steps):
            ran.append(index)
            step()
        # handed with the minute (3): the minute runs at 4, its kline at 5, the kline's trades at 6
        self.assertEqual(got, [(6, close - 1_000_000)])

    def test_a_repeated_or_revised_bar_never_reaches_the_source_twice(self):
        # Binance may push a closed kline again (audit loopback s10_dup_live): the source would decide twice on one bar.
        seen: list = []
        btc = self.source(seen)
        kind = BarType.from_str("BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL")
        with mock.patch.object(paper_journal, "journal") as journal:
            for at, stamp in ((10, MINUTE_NS), (11, MINUTE_NS), (12, 0), (13, 2 * MINUTE_NS), (14, 3 * MINUTE_NS)):
                btc.on_bar(SimpleNamespace(bar_type=kind, ts_event=stamp, ts_init=at))
        self.assertEqual(seen, [("BTC", "bar", 10), ("BTC", "bar", 13)])  # the last still held for its dispatch
        self.assertEqual([call.kwargs for call in journal.call_args_list if call.args[0] == "bar_repeated"],
                         [{"bar_type": str(kind), "after_ns": MINUTE_NS, "received_ns": MINUTE_NS},
                          {"bar_type": str(kind), "after_ns": MINUTE_NS, "received_ns": 0}])

    def test_a_kline_the_source_receives_late_is_journalled(self):
        # Re-judge C-142 (user 2026-11-21, 「批准」): a kline longer than a minute the source receives late gets a
        # late_aggregate row, which lets `paper compare` attribute what the source decided on it.
        btc, written = self.source([]), []
        kind = BarType.from_str("BTCUSDT-PERP.BINANCE-15-MINUTE-LAST-EXTERNAL")
        end = DAY + 15 * MINUTE_NS
        stamped = end - 1_000_000  # Binance's kline, 1 ms before its close
        late = end + realtime.AGGREGATE_LATE_NS
        minute = BarType.from_str("BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL")
        rows = realtime.MarketRows(lambda kind, **fields: written.append((kind, fields)))
        with mock.patch.object(paper_journal, "MARKET", rows):
            with mock.patch.object(realtime.time, "time_ns", return_value=late):
                btc.on_bar(SimpleNamespace(bar_type=kind, ts_event=stamped, ts_init=1))  # not yet late
            with mock.patch.object(realtime.time, "time_ns", return_value=late + 1):
                btc.on_bar(SimpleNamespace(bar_type=kind, ts_event=stamped, ts_init=2))
                btc.on_bar(SimpleNamespace(bar_type=minute, ts_event=end, ts_init=3))  # the Recorder's: a bar row
        self.assertEqual(written, [("late_aggregate", {"bar_type": str(kind), "ts_event": stamped})])

    def test_a_fill_stamped_before_released_callbacks_is_recorded_late(self):
        btc = self.source([])
        btc.on_bar(self.bar(1))
        self.now[0] = DAY + 5
        btc.on_bar(self.bar(2))  # releases the first bar, held at DAY
        filled = type("OrderFilled", (), {"strategy_id": "R1-BTCUSDT", "client_order_id": "O-1", "ts_event": DAY})()
        with mock.patch.object(paper_journal, "journal") as journal, \
                mock.patch.object(paper_source, "_event_fields", return_value={}):
            btc.on_order_event(filled)
            filled.ts_event = DAY + 1  # matched by the second bar, whose callbacks still wait
            btc.on_order_event(filled)
        late = [call for call in journal.call_args_list if call.args[0] == "release_late"]
        self.assertEqual(len(late), 1)
        self.assertEqual((late[0].kwargs["code"], late[0].kwargs["released_ns"]), ("PAPER_RELEASE_LATE", DAY))


    def test_a_handed_pre_close_is_journalled_and_waits_with_the_held_bar_for_its_fills(self):
        """#4093: the PRE_CLOSE the runner hands a source (engine.delisting), which rc7's adapter never sends."""
        from engine import delisting
        seen: list = []
        native: list = []

        class Native:
            def subscribe_instrument_status(self, instrument_id):
                native.append(instrument_id)

        class Source(Native):
            def on_start(self):
                self.subscribe_instrument_status(IID)

            def on_bar(self, bar):
                seen.append(("bar", bar.ts_init))

            def on_instrument_status(self, status):
                seen.append(("status", status.action.name))
        cls = type("PaperStatus", (paper_source._PaperConfigured, Source), {
            **paper_source.paper_callbacks(Source), "clock": None, "cache": mock.Mock()})
        source = object.__new__(cls)
        source._paper_held, source._paper_released_ns = [], 0
        source._paper_cadence = {str(IID): mock.Mock(**{"mark.return_value": False})}
        paper.strategy_runtime.STRATEGIES["BTC"] = source
        Source.on_start(source)
        self.assertEqual(native, [IID])  # the native subscription still carries rc7's own statuses
        due = DAY + MINUTE_NS
        self.now[0] = due
        source.on_bar(HoldTests.bar(due))  # held for the fills the Sandbox matched on it
        rows = delisting.rows_by_instrument([{"symbol": "BTCUSDT", "contractType": "PERPETUAL", "status": "TRADING",
                                              "deliveryDate": (DAY + 7 * DAY_NS) // 10**6}])
        with mock.patch.object(paper_journal, "JOURNAL") as journal:
            delisting.announce(rows, due, lambda handed, status: handed._paper_status(status))  # the recorder's timer
            self.assertEqual(seen, [], "it releases no held callback: the bar still waits for its fills")
            source.on_mark_price(mark(due + 1))  # the next data dispatch
        self.assertEqual(seen, [("bar", due), ("status", "PRE_CLOSE")])
        [call] = journal.write.call_args_list
        self.assertEqual((call.args[0], call.kwargs["instrument_id"], call.kwargs["source"]),
                         ("instrument_status", str(IID), "delisting"))
        self.assertIn("PRE_CLOSE", call.kwargs["status"])
        self.assertEqual((call.kwargs["action"], call.kwargs["ts_event"]), ("PRE_CLOSE", due))  # `paper compare` reads them


class MetricsJournalTests(unittest.TestCase):
    """engine.paper journals each metrics row the Feed hands a source and each unsubscribe of metrics it followed,
    which `paper compare` checks against the archive (crosscheck.fed.compare)."""

    setUp = HoldTests.setUp

    def row(self, ts_event: int = DAY):
        from nautilus_trader.model import CustomData
        from engine.strategy import Metrics, metrics_data_type
        found = Metrics(IID, Decimal("97897.565").quantize(Decimal("1e-16")), Decimal("3.6904"), None,
                        Decimal("2.0001"), ts_event, ts_event + 5 * MINUTE_NS)
        return CustomData(metrics_data_type(str(IID)), found)

    def instance(self, seen: list | None):
        class Reads:
            def on_data(self, data):
                seen.append(data.data.ts_event)

        class Ignores:
            pass
        instance = type("Metered", (), {**paper_source.paper_callbacks(Ignores if seen is None else Reads), "clock": None})()
        instance._paper_held, instance._paper_released_ns = [], 0
        paper.strategy_runtime.STRATEGIES["BTC"] = instance
        return instance

    def test_each_row_handed_over_is_journalled_before_it_is_held_whether_or_not_the_source_reads_it(self):
        for seen in ([], None):
            with self.subTest(reads=seen is not None), mock.patch.object(paper_journal, "JOURNAL") as journal:
                self.instance(seen).on_data(self.row())
                self.assertEqual(journal.market.call_args_list, [mock.call(
                    "metrics", instrument_id=str(IID), ts_event=DAY, sum_open_interest="97897.5650000000000000",
                    count_toptrader_long_short_ratio="3.6904", sum_toptrader_long_short_ratio=None,
                    count_long_short_ratio="2.0001")])
                if seen is not None:
                    self.assertEqual(seen, [], "held until the next data dispatch, as every data callback")
                    paper_source.release_before(HoldTests.bar(DAY + 1))
                    self.assertEqual(seen, [DAY])

    def test_the_feeds_hand_over_reaches_the_journal_through_the_paper_class(self):
        """The class paper_class builds: engine.feed.Feed's own step hands the row to the journalling on_data."""
        from engine import feed, metrics
        kind = open_interest()

        class Ignores:
            pass
        cls = type("PaperMetered", (paper_source._PaperConfigured, Ignores), {**paper_source.paper_callbacks(Ignores), "clock": None})
        source = object.__new__(cls)
        source._runner_feed({"Metrics": kind})
        found = {name: Decimal("1.5").quantize(metrics.EXACT) for name in metrics.ENDPOINTS}
        state = {"kind": kind, "instrument_id": str(IID), "ts_event": DAY}
        feed.row_of(kind, str(IID), DAY)["found"] = found
        self.addCleanup(feed.ROWS.clear)
        with mock.patch.object(paper_journal, "JOURNAL") as journal:
            self.assertTrue(source._runner_step(state, DAY + VISIBLE_NS))
        self.assertEqual(journal.market.call_args_list, [mock.call("metrics", instrument_id=str(IID), ts_event=DAY,
                                                            **{name: "1.5000000000000000" for name in metrics.ENDPOINTS})])

    def test_the_feeds_hand_over_releases_no_held_callback_before_its_fills(self):
        """The Feed hands a row over from its timer, which rc7's live runner takes before the execution events queued
        with it: a bar's held on_bar still waits for its fills (2026-11-15 Paper trial: a BNB on_bar saw its entry
        ACCEPTED with 0 filled, then release_late), and the row, due after the bar, waits for a dispatch after the bar's
        on_bar ran, so it sees the fills that on_bar's orders caused, as in a replay (#5123)."""
        from engine import feed, metrics
        kind = open_interest()
        seen: list = []

        class Source:
            def on_bar(self, bar):
                seen.append(("bar", bar.ts_init))

            def on_data(self, data):
                seen.append(("metrics", data.data.ts_event))
        cls = type("PaperHeld", (paper_source._PaperConfigured, Source), {**paper_source.paper_callbacks(Source), "clock": None})
        source = object.__new__(cls)
        source._paper_held, source._paper_released_ns = [], 0
        source._paper_cadence = {str(IID): mock.Mock(**{"mark.return_value": False})}
        source._runner_feed({"Metrics": kind})
        paper.strategy_runtime.STRATEGIES["BTC"] = source
        due = DAY + VISIBLE_NS
        self.now[0] = due
        source.on_bar(HoldTests.bar(due))  # held for the fills the Sandbox matched on it
        found = {name: Decimal("1.5").quantize(metrics.EXACT) for name in metrics.ENDPOINTS}
        state = {"kind": kind, "instrument_id": str(IID), "ts_event": DAY}
        feed.row_of(kind, str(IID), DAY)["found"] = found
        self.addCleanup(feed.ROWS.clear)
        filled = type("OrderFilled", (), {"strategy_id": "R1-BTCUSDT", "client_order_id": "O-1", "ts_event": due})()
        with mock.patch.object(paper_journal, "JOURNAL") as journal, mock.patch.object(paper_source, "_event_fields", return_value={}):
            self.assertTrue(source._runner_step(state, due))  # the Feed's tick
            self.assertEqual(seen, [], "the bar's on_bar waits for its fills, the row with it")
            source.on_order_event(filled)  # the execution channel, after the timer
            source.on_mark_price(mark(due + 1))  # the next data dispatch
            self.assertEqual(seen, [("bar", due)], "the row waits for the fills of what the bar's on_bar sent")
            source.on_mark_price(mark(due + MINUTE_NS))  # a dispatch after it
        self.assertEqual(seen, [("bar", due), ("metrics", DAY)])
        self.assertEqual([call.args[0] for call in journal.method_calls], ["metrics", "order"],
                         "no release_late: the fill reached the cache before the on_bar of its bar ran")
        self.assertEqual(source._paper_held, [])

    def test_metrics_followed_in_on_start_are_fixed_and_a_recovery_follows_from_its_cut(self):
        """#3783: following metrics in on_start no longer defers every checkpoint; following or unfollowing once the run
        is ready (or on a back-filled bar) is a change a recovery's on_start would not repeat."""
        from engine import feed
        kind = open_interest()
        cut = DAY + 7 * MINUTE_NS
        clock = mock.Mock(**{"timer_names.return_value": [], "timestamp_ns.return_value": DAY + 20 * MINUTE_NS})
        cases = {  # (ready, handing, feed_after): (changed, the first row's stamp)
            "a first start": ((False, None, None), (False, DAY + 15 * MINUTE_NS)),
            "a recovery's start": ((False, None, cut), (False, DAY)),
            "on a back-filled bar": ((False, ("bar",), None), (True, DAY + 15 * MINUTE_NS)),
            "a ready run": ((True, None, None), (True, DAY + 15 * MINUTE_NS)),
        }
        for name, ((ready, handing, after), expected) in cases.items():
            with self.subTest(name):
                source = object.__new__(paper_source._PaperConfigured)
                source._runner_feed({"Metrics": kind})
                source._paper_subscription_changes = False
                session = SimpleNamespace(ready=ready, handing=handing, feed_after=lambda after=after: after)
                with mock.patch.object(paper_source._PaperConfigured, "_runner_clock", return_value=clock), \
                        mock.patch.object(paper_journal, "SESSION", session):
                    source._runner_follow(kind, str(IID))
                self.assertEqual((source._paper_subscription_changes, source._runner_followed["metrics", str(IID)]["ts_event"]),
                                 expected)
        source._paper_subscription_changes = False
        clock.timer_names.return_value = [feed.TIMER]
        with mock.patch.object(paper_source._PaperConfigured, "_runner_clock", return_value=clock), \
                mock.patch.object(paper_journal, "JOURNAL"):
            source._runner_unfollow(open_interest(), str(IID))
        self.assertTrue(source._paper_subscription_changes, "a recovery's on_start would follow it again")

    def test_an_unsubscribe_of_metrics_the_source_followed_is_journalled(self):
        source = object.__new__(paper_source._PaperConfigured)
        source._runner_followed = {("metrics", str(IID)): {}}
        clock = mock.Mock(**{"timer_names.return_value": ["runner-feed"]})
        with mock.patch.object(paper_source._PaperConfigured, "_runner_clock", return_value=clock), \
                mock.patch.object(paper_journal, "JOURNAL") as journal:
            source._runner_unfollow(open_interest(), str(IID))
            source._runner_unfollow(open_interest(), str(IID))  # no longer followed: nothing to record
        self.assertEqual(journal.market.call_args_list, [mock.call("metrics_unsubscribed", instrument_id=str(IID))])
        self.assertEqual(source._runner_followed, {})
        clock.cancel_timer.assert_called_with("runner-feed")


class TradeSubscriptionTests(unittest.TestCase):
    def setUp(self):
        paper_start(self)
        patcher = mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_trade_or_unserved_metrics_subscription_stops_the_run(self):
        self.assertTrue(issubclass(paper_source._PaperConfigured, paper.strategy_runtime.Subscriptions))
        held = (paper_journal.STOP, paper_journal.STOP_REASON, paper.strategy_runtime.BREACHES)
        for value in held:
            self.addCleanup(value.clear)
        for code, subscription in (
                ("TRADES_NOT_SERVED", "R1-BTCUSDT: subscribe_trades BTCUSDT-PERP.BINANCE"),
                ("METRICS_NOT_SERVED",
                 "R1-BTCUSDT: subscribe_data Metrics for ETHUSDT-PERP.BINANCE, which this run does not stream")):
            for value in held:
                value.clear()
            recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
            with self.subTest(code=code), mock.patch.object(paper_journal, "journal") as journal, \
                    mock.patch.object(recorder, "_protection"):
                recorder.on_stop_timer(None)
                self.assertFalse(paper_journal.STOP.is_set())
                paper.strategy_runtime.BREACHES.append((code, subscription))
                recorder.on_stop_timer(None)
                self.assertEqual(paper_journal.STOP_REASON, [code])
                journal.assert_called_once_with("refusal", code=code, subscriptions=[subscription])


class HeldSubscriptionTests(unittest.TestCase):
    """#7040: a held run warms nothing, so its recorder asks again, or the stop of a position whose stream was lost never fills."""

    def test_only_a_held_run_asks_again_for_its_marks_and_minutes(self):
        for held in (True, False):
            recorder, alerts, asked = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {})), {}, []
            clock = mock.Mock(set_time_alert_ns=lambda name, at, callback: alerts.setdefault(name, (at, callback)))
            others = {name: mock.Mock() for name in ("subscribe_funding_rates", "subscribe_instrument_status", "subscribe_instrument", "subscribe_trades")}
            with self.subTest(held), mock.patch.object(paper_recorder.Recorder, "clock", clock), mock.patch.multiple(recorder, **others), \
                    mock.patch.object(recorder, "subscribe_bars", lambda kind: asked.append(str(kind))), \
                    mock.patch.object(recorder, "subscribe_mark_prices", lambda name: asked.append(str(name))), \
                    mock.patch.object(paper_journal, "SESSION", SimpleNamespace(held=held)):
                began = time.time_ns()
                recorder.start_subscriptions()
                for _, callback in alerts.values():
                    callback(None)
                self.assertEqual(len(alerts), len(paper_recorder.warmup_venue.AGAIN) if held else 0)
                self.assertTrue(all(at > began for at, _ in alerts.values()))
                self.assertEqual((len(asked), len(set(asked))), (2 + 2 * len(alerts),) * 2)
                self.assertEqual({name.split("-")[0].upper() for name in asked}, {"BTCUSDT"})


class JournalFailureTests(unittest.TestCase):
    """A write the disk refuses stops the run without raising into a callback: the source still gets the event."""

    FULL = OSError(28, "No space left on device")

    def setUp(self):
        paper_start(self)
        shown = mock.patch("builtins.print")
        self.shown = shown.start()
        self.addCleanup(shown.stop)

    @staticmethod
    def refusing(journal, **calls):
        """The journal's stream replaced by one whose given calls raise (the real one closed first)."""
        journal._stream.close()
        journal._stream = mock.Mock(close=mock.Mock(), **{name: mock.Mock(side_effect=error) for name, error in calls.items()})

    def journal(self, stops: list):
        import tempfile
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        journal = paper_journal.Journal(Path(directory.name), on_failure=lambda: stops.append("stop"))
        self.addCleanup(journal.close)
        return journal

    def test_the_first_refused_line_latches_the_failure_stops_the_run_once_and_nothing_follows_it(self):
        stops: list = []
        journal = self.journal(stops)
        journal.write("bar")
        self.refusing(journal, write=self.FULL)
        journal.write("order")
        journal.write("position")
        self.assertEqual((stops, journal.failure), (["stop"], "OSError: [Errno 28] No space left on device"))
        journal._stream.write.assert_called_once()  # nothing is written after the gap
        self.shown.assert_called_once()
        with self.assertRaises(OSError):
            journal.sync()
        journal.state({"positions": []})  # skipped, not raised
        self.assertFalse((journal.output / "state.json").exists())

    def test_market_rows_go_in_one_write_with_the_next_line_the_timer_or_the_recovery_point(self):
        """#6874: a row a write held the node's thread on a slow disk, and with it every later bar and order."""
        journal = self.journal([])
        path = journal.output / "events.jsonl"
        self.minute(7)
        journal.market("bar", ts_event=7 * MINUTE_NS - 1)  # a minute's first row does not wait
        kinds = lambda: [json.loads(line)["kind"] for line in path.read_text().splitlines()]  # noqa: E731
        for ends in (lambda: journal.write("order"), journal.flush, journal.sync, journal.close):
            before = kinds()
            journal.market("bar", ts_event=7 * MINUTE_NS - 1)
            journal.market("metrics")
            self.assertEqual(kinds(), before)
            with mock.patch.object(journal, "_stream", wraps=journal._stream) as stream:
                ends()
            self.assertEqual(stream.write.call_count, 1)
            self.assertEqual(kinds()[len(before):], ["bar", "metrics", *(["order"] if len(before) == 1 else [])])

    def test_a_minutes_first_row_does_not_wait_so_a_kill_shortens_no_compared_window(self):
        """The last line's minute ends the window a killed run is compared in (paper.compare.window), and what differs in
        the window's last minute is its end's: one minute less excused a difference of the minute before."""
        journal, minutes = self.journal([]), []
        for minute in (7, 8):
            self.minute(minute)
            for _ in range(3):
                journal.market("metrics")
            minutes.append([json.loads(line)["wall_ns"] // MINUTE_NS for line in (journal.output / "events.jsonl").read_text().splitlines()])
        self.assertEqual(minutes, [[7], [7, 7, 7, 8]])
        self.minute(7)  # the clock set back
        journal.market("metrics")
        self.assertEqual(len((journal.output / "events.jsonl").read_text().splitlines()), 7)
        journal.market("bar", ts_event=7 * MINUTE_NS - 1)
        self.assertEqual(len((journal.output / "events.jsonl").read_text().splitlines()), 7)
        journal.market("bar", ts_event=6 * MINUTE_NS - 1)  # over a minute late
        self.assertEqual(len((journal.output / "events.jsonl").read_text().splitlines()), 9)

    def minute(self, at: int):
        clock = mock.patch.object(paper_journal.time, "time_ns", return_value=at * MINUTE_NS)
        clock.start()
        self.addCleanup(clock.stop)

    def test_a_refused_market_row_stops_the_run_and_no_recovery_point_follows_it(self):
        stops: list = []
        journal = self.journal(stops)
        self.minute(7)
        journal.market("bar", ts_event=7 * MINUTE_NS - 1)
        self.refusing(journal, write=self.FULL)
        journal.market("bar", ts_event=7 * MINUTE_NS - 1)
        self.assertEqual(stops, [])
        with self.assertRaises(OSError):
            journal.sync()
        journal.write("order")
        journal._stream.write.assert_called_once()
        self.assertEqual(stops, ["stop"])

    def test_the_rows_that_wait_are_written_when_another_file_is_refused(self):
        journal = self.journal(stops := [])
        journal.market("bar", ts_event=7 * MINUTE_NS - 1)
        journal.fail(self.FULL)
        journal.market("bar", ts_event=7 * MINUTE_NS - 1)
        journal.write("order")
        self.assertEqual((stops, [json.loads(line)["kind"] for line in (journal.output / "events.jsonl").read_text().splitlines()]),
                         (["stop"], ["bar"]))

    def test_a_refused_flush_or_state_file_is_the_same_failure(self):
        for name in ("sync", "state"):
            with self.subTest(name):
                stops: list = []
                journal = self.journal(stops)
                if name == "sync":
                    self.refusing(journal, flush=self.FULL)
                    with self.assertRaises(OSError):
                        journal.sync()
                else:
                    with mock.patch.object(paper_journal, "atomic", side_effect=self.FULL):
                        journal.state({})
                self.assertEqual((stops, journal.failure is not None), (["stop"], True))

    def test_a_source_still_gets_the_order_event_its_journal_line_could_not_be_written_for(self):
        stops: list = []
        journal = self.journal(stops)
        self.refusing(journal, write=self.FULL)
        seen: list = []

        class Source:
            def on_order_event(self, event):
                seen.append(event)

            def on_position_event(self, event):
                seen.append(event)

        instance = type("Journaled", (), {**paper_source.paper_callbacks(Source), "clock": None})()
        instance._paper_released_ns = 0
        event = type("OrderFilled", (), {"strategy_id": "R1-BTCUSDT", "client_order_id": "O-1", "ts_event": DAY})()
        with mock.patch.object(paper_journal, "JOURNAL", journal), mock.patch.object(paper_source, "_event_fields", return_value={}):
            instance.on_order_event(event)
            instance.on_position_event(event)
        self.assertEqual(seen, [event, event])
        self.assertEqual(stops, ["stop"])

    def test_the_runs_own_disk_operations_latch_instead_of_raising_and_without_a_journal_they_raise(self):
        stops: list = []
        journal = self.journal(stops)

        def full():
            raise self.FULL
        with mock.patch.object(paper_journal, "JOURNAL", journal):
            paper_journal.disk(full)
        self.assertEqual(stops, ["stop"])
        with mock.patch.object(paper_journal, "JOURNAL", None), self.assertRaises(OSError):
            paper_journal.disk(full)

    def test_a_runner_whose_journal_failed_exits_with_the_status_the_seal_reads(self):
        args = SimpleNamespace(symbols=[], strategy_file=Path("s.py"), strategy_class="C", strategy_sha256="x")
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(paper, "parse", return_value=args), \
                mock.patch.object(paper, "_main", return_value=True), mock.patch.object(paper, "Signals"):
            raised = refused(paper.main, [], error=SystemExit)
        self.assertEqual(raised.code, paper.JOURNAL_FAILED_EXIT)
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch.object(paper, "parse", return_value=args), \
                mock.patch.object(paper, "_main", return_value=False), mock.patch.object(paper, "Signals"):
            paper.main([])


class KlineEventTests(unittest.TestCase):
    """Binance's time for each closed kline (engine.kline_events) is journalled on the node's thread, each second
    before the checkpoint cut, so a cut's journal bytes hold every line written before it."""

    def test_the_timer_journals_the_closed_klines_before_it_cuts(self):
        self.addCleanup(paper_journal.STOP.clear)
        recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        calls = mock.Mock()
        klines = SimpleNamespace(drain=lambda: [(str(IID), 59_999_000_000, 60_005_000_000)],
                                 drain_states=lambda: [("up", 58_000_000_000, None),
                                                       ("down", 61_000_000_000, "silent")])
        session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock()), ready=True, held=False, refused=None, supported=True,
                                  callback=nullcontext, try_cut=calls.try_cut)
        with mock.patch.object(paper_recorder.paper_terms, "QUEUE", ["an entry"]), mock.patch.object(paper_recorder.paper_terms, "release", calls.release), \
                mock.patch.object(paper_journal, "KLINES", klines), mock.patch.object(paper_journal, "SESSION", session), \
                mock.patch.object(paper_journal, "JOURNAL", SimpleNamespace(market=calls.journal, flush=calls.flush)), mock.patch.object(recorder, "_protection"), \
                mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock):
            recorder.on_stop_timer(None)
        self.assertEqual(calls.mock_calls[:6], [
            mock.call.journal("kline_socket", state="up", at_ns=58_000_000_000),
            mock.call.journal("kline_socket", state="down", at_ns=61_000_000_000, reason="silent"),
            mock.call.journal("kline_events", ts_event=59_999_000_000, sent_ms=[["BTCUSDT", 6]]),
            mock.call.flush(),  # a disk that refuses it stops the run, so no entry is sent on what it lost
            mock.call.release(mock.ANY, mock.ANY, stopping=mock.ANY, pausing=mock.ANY, missing=mock.ANY, waits=False, unheard=None),
            mock.call.try_cut(mock.ANY)])


class CacheLivenessTests(unittest.TestCase):
    """The native cache child is watched every second: a dead one ends the run with a reason, as a refused one."""

    def test_a_dead_cache_stops_the_run_with_its_own_reason_and_a_live_one_does_not(self):
        held = (paper_journal.STOP, paper_journal.STOP_REASON)
        for value in held:
            self.addCleanup(value.clear)
        recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        health = mock.Mock()
        session = SimpleNamespace(backend=SimpleNamespace(health=health), ready=True, held=False, try_cut=mock.Mock())
        with mock.patch.object(paper_journal, "SESSION", session), \
                mock.patch.object(paper_journal, "journal") as journal, \
                mock.patch.object(recorder, "_protection"), \
                mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock):
            recorder.on_stop_timer(None)
            self.assertFalse(paper_journal.STOP.is_set())
            session.try_cut.assert_called_once()
            health.side_effect = CacheUnavailable("OSError: the native cache process exited with -9")
            recorder.on_stop_timer(None)
        self.assertEqual(paper_journal.STOP_REASON, ["PAPER_CACHE_UNAVAILABLE"])
        journal.assert_called_once_with("refusal", code="PAPER_CACHE_UNAVAILABLE",
                                        reason="OSError: the native cache process exited with -9")

    def test_a_run_already_stopping_is_not_probed(self):
        self.addCleanup(paper_journal.STOP.clear)
        self.addCleanup(paper_journal.STOP_REASON.clear)
        paper_journal.STOP.set()
        paper_journal.STOP_REASON.append("STOP_FILE")
        recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        health = mock.Mock(side_effect=CacheUnavailable("gone"))
        session = SimpleNamespace(backend=SimpleNamespace(health=health), ready=True, supported=False, saved=None,
                                  held=False, holding=False)
        with mock.patch.object(paper_journal, "SESSION", session), \
                mock.patch.object(paper_journal, "journal") as journal, \
                mock.patch.object(recorder, "_protection"), \
                mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock,
                                  return_value=SimpleNamespace(orders_open=list, positions_open=list)):
            recorder.on_stop_timer(None)
        health.assert_not_called()
        self.assertEqual(paper_journal.STOP_REASON, ["STOP_FILE"])
        self.assertEqual([call.args[0] for call in journal.call_args_list], ["stop_requested"])


class RecorderGuardTests(unittest.TestCase):
    """#6934: an exception out of the recorder's own callback was logged by Nautilus alone, and the run went on."""

    def setUp(self):
        for value in (paper_journal.STOP, paper_journal.STOP_REASON, strategy_runtime.FAILURES, strategy_runtime._SIGNATURES):
            self.addCleanup(value.clear)
        self.enterContext(mock.patch.object(paper_journal, "SESSION", SimpleNamespace(
            callback=nullcontext, saved=None, supported=False, holding=False)))
        self.recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        self.recorder.handle = self.handle = mock.Mock()

    def test_every_data_callback_leaves_a_receipt_and_asks_for_the_stop(self):
        names = [name for name in vars(paper_recorder.Recorder) if name.startswith("on_") and name not in ("on_start", "on_stop_timer")]
        self.assertEqual(len(names), 6)
        for name in names:
            with self.subTest(name):
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()
                strategy_runtime.clear_failures()
                getattr(self.recorder, name)(None)  # no event: its body raises
                self.assertEqual(paper_journal.STOP_REASON, ["PAPER_RECORDER_FAILED"])
                self.assertEqual([receipt["stage"] for receipt in strategy_runtime.FAILURES], [f"recorder:{name}"])
        self.handle.stop.assert_not_called()  # the timer runs the stop sequence

    def test_a_stop_sequence_that_fails_cancels_first_and_stops_the_node_once_the_cancels_had_their_time(self):
        now = [100.0]
        with mock.patch.object(paper_journal, "flush", side_effect=RuntimeError("boom")), \
                mock.patch.object(paper_recorder.time, "monotonic", lambda: now[0]), \
                mock.patch.object(paper_recorder.Recorder, "cache", mock.Mock(positions_open=list, orders_open=list, orders=list)), \
                mock.patch.object(paper_journal, "journal") as journal, mock.patch.object(self.recorder, "_cancel_all") as cancel:
            self.recorder.on_stop_timer(None)
            cancel.assert_not_called()  # the stop is asked for; the next tick runs it
            self.recorder.on_stop_timer(None)
            cancel.assert_called_once_with()
            self.assertEqual(journal.call_args.args, ("stop_requested",))
            now[0] += paper_recorder.STOP_CANCEL_SECONDS - 1
            self.recorder.on_stop_timer(None)
            self.handle.stop.assert_not_called()
            now[0] += 1
            self.recorder.on_stop_timer(None)
            self.recorder.on_stop_timer(None)
            cancel.assert_called_once_with()
        self.handle.stop.assert_called_once_with()
        self.assertEqual(paper_journal.STOP_REASON, ["PAPER_RECORDER_FAILED"])


class RenewalTests(unittest.TestCase):
    """#6605: Binance's cut after 24 h could fall over a minute's last MARK, and a sound run's comparison diverged."""

    def setUp(self):
        self.now, self.second, self.old = 1000.0, 30, paper_recorder.RENEW_AFTER_SECONDS
        session = mock.MagicMock(ready=True, held=False)
        self.recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        for target, name, value in (
                (paper_journal, "SESSION", session), (paper_recorder.time, "monotonic", lambda: self.now),
                (paper_recorder.time, "gmtime", lambda: SimpleNamespace(tm_sec=self.second)),
                (self.recorder, "_protection", mock.Mock()), (self.recorder, "_check_terms", mock.Mock()),
                (paper_recorder.Recorder, "clock", mock.Mock()), (paper_recorder.Recorder, "cache", mock.Mock()),
                (paper_recorder.Recorder, "subscribe_socket_state", mock.Mock()),
                (paper_recorder.Recorder, "reconnect_socket", mock.Mock())):
            self.enterContext(mock.patch.object(target, name, value))
        self.renewed = paper_recorder.Recorder.reconnect_socket

    def socket(self, state, endpoint="market"):
        self.recorder.on_socket_state(SimpleNamespace(client_id="BINANCE", endpoint=endpoint, state=state, ts_event=1))

    def renewals(self, now: float, second: int = 30) -> list[str]:
        self.now, self.second = now, second
        self.recorder.on_stop_timer(None)
        found = [call.args[1] for call in self.renewed.call_args_list]
        self.renewed.reset_mock()
        return found

    def test_the_first_connections_are_heard_of(self):
        """rc7 hands on the events of the startup only to who subscribes at once."""
        paper_journal.SESSION.start.side_effect = lambda *_: self.recorder.subscribe_socket_state.assert_called_once_with()
        self.recorder.on_start()
        paper_journal.SESSION.start.assert_called_once()

    def test_an_old_connection_is_renewed_in_the_middle_of_a_minute(self):
        self.socket(SocketState.CONNECTED)
        self.assertEqual([self.renewals(999 + self.old), self.renewals(1000 + self.old, 19), self.renewals(1000 + self.old, 41)],
                         [[], [], []])
        self.assertEqual(self.renewals(1000 + self.old, 20), ["market"])
        self.socket(SocketState.CONNECTED)
        self.assertEqual([self.renewals(1001 + self.old), self.renewals(1000 + 2 * self.old, 40)], [[], ["market"]])

    def test_none_is_renewed_while_another_is_down(self):
        self.socket(SocketState.CONNECTED)
        self.socket(SocketState.CONNECTED, "public")
        self.assertEqual([self.renewals(1000 + self.old), self.renewals(1001 + self.old)], [["market"], []])
        self.socket(SocketState.DISCONNECTED)
        self.assertEqual(self.renewals(1060 + self.old), [])
        self.socket(SocketState.CONNECTED)
        self.assertEqual(self.renewals(1120 + self.old), ["public"])


class PauseTests(unittest.TestCase):
    """A pause and a refused recovery leave the working orders as they are (docs/plans/
    paper-recovery-open-orders-20261117.zh.md); a pause first waits for the orders in flight."""

    def setUp(self):
        for value in (paper_journal.STOP, paper_journal.STOP_REASON):
            self.addCleanup(value.clear)
        self.recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        self.recorder.handle = mock.Mock()
        self.source = mock.Mock(_paper_held=[])
        self.source._runner_membership.scheduled = False
        self.orders: list = []
        self.positions: list = []
        self.cancel = mock.Mock()
        self.arriving = mock.Mock(return_value=False)
        for patcher in (mock.patch.object(self.recorder, "_protection"),
                        mock.patch.object(self.recorder, "_arriving", self.arriving),
                        mock.patch.object(order_rules.OrderRules, "cancel_all_orders", self.cancel),
                        mock.patch.dict(paper.strategy_runtime.STRATEGIES, {str(IID): self.source}, clear=True),
                        mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock,
                                          return_value=SimpleNamespace(orders_open=lambda: list(self.orders),
                                                                       positions_open=lambda: list(self.positions),
                                                                       **order_indexes(lambda: list(self.orders)))),
                        mock.patch.object(paper.checkpoint, "dirty")):
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def working(status: str, kind: str = "STOP_MARKET"):
        return SimpleNamespace(is_closed=False, status=getattr(OrderStatus, status), client_order_id="O-1", instrument_id=IID,
                               order_type=getattr(OrderType, kind), trigger_type=TriggerType.DEFAULT,
                               price=Price.from_str("1.0"), trigger_price=Price.from_str("1.0"))

    def test_a_refused_recovery_journals_why_and_stops_without_cancelling_the_restored_orders(self):
        """A disk refusing the dirty marker, written on the node's timer, stops it as the journal's failure: an
        OSError out of the timer would end the native dispatch (#4926)."""
        self.orders.append(self.working("ACCEPTED"))
        reason = "O-1 (SELL STOP_MARKET at 99000.0) was touched in the interruption"
        for disk_error, stop_reason in ((None, "PAPER_RECOVERY_UNAVAILABLE"),
                                        (OSError(28, "No space left on device"), "PAPER_JOURNAL_WRITE_FAILED")):
            with self.subTest(stop_reason=stop_reason):
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()
                self.cancel.reset_mock()
                self.recorder.handle, self.recorder.stopping_since = mock.Mock(), None
                handle = self.recorder.handle
                paper.checkpoint.dirty.side_effect = disk_error
                failed = SimpleNamespace(flush=mock.Mock(),
                                         fail=lambda exc: paper_journal.request_stop(paper.JOURNAL_WRITE_FAILED))
                session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock(), output=Path("out")),
                                          ready=False, refused=reason, restore_deadline=float("inf"), supported=True,
                                          held=False, saved={"sources": {}}, before_stop=mock.Mock(),
                                          try_cut=mock.Mock())
                with mock.patch.object(paper_journal, "SESSION", session), \
                        mock.patch.object(paper_journal, "JOURNAL", failed), \
                        mock.patch.object(paper_journal, "journal") as journal:
                    self.recorder.on_stop_timer(None)
                    self.recorder.on_stop_timer(None)
                self.assertEqual(paper_journal.STOP_REASON, [stop_reason])
                if disk_error is None:
                    self.assertEqual(journal.call_args_list[0], mock.call(
                        "refusal", code="PAPER_RECOVERY_UNAVAILABLE", reason=reason))
                self.cancel.assert_not_called()
                handle.stop.assert_called_once()
                session.try_cut.assert_not_called()

    def test_a_recovery_refused_at_its_deadline_stays_refused_for_a_start_that_completes_later(self):
        """A holder's read or a warm-up that ends after the deadline must not start anything: the run is already
        stopping as a pause, and a late start would cancel the restored entries (Session.maybe_begin)."""
        session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock(), output=Path("out")), ready=False,
                                  refused=None, restore_deadline=0.0, supported=False, held=True,
                                  saved={"sources": {}}, before_stop=mock.Mock(), try_cut=mock.Mock())
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            self.recorder.on_stop_timer(None)
        self.assertEqual(session.refused, "native initialization did not complete")
        self.assertEqual(paper_journal.STOP_REASON, ["PAPER_RECOVERY_UNAVAILABLE"])

    def test_a_pause_waits_for_the_orders_in_flight_then_stops_without_cancelling(self):
        self.orders.extend([self.working("ACCEPTED"), self.working("SUBMITTED")])
        session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock()), ready=True, refused=None, held=False,
                                  supported=True, saved=None, before_stop=mock.Mock(), try_cut=mock.Mock(),
                                  due=mock.Mock(return_value=None))
        handle = self.recorder.handle
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            paper_journal.request_stop("SIGTERM")
            self.recorder.on_stop_timer(None)
            self.recorder.on_stop_timer(None)
            handle.stop.assert_not_called()
            self.orders[1] = self.working("ACCEPTED")  # the venue answered
            self.recorder.on_stop_timer(None)
        session.before_stop.assert_called_once()
        handle.stop.assert_called_once()
        self.cancel.assert_not_called()

    def test_only_a_pause_that_saves_its_sources_state_ends_a_waiting_entry(self):
        """#6839: a refused recovery and a held run without the protocol save none."""
        for supported, ready, reason, ends in ((True, True, "SIGTERM", True), (True, False, "SIGTERM", False),
                                               (False, True, "SIGTERM", False), (True, True, "STOP_FILE", False)):
            with self.subTest(supported=supported, ready=ready, reason=reason):
                session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock()), ready=ready, refused=None, held=False, holding=not supported,
                                          supported=supported, saved=None, callback=nullcontext, restore_deadline=float("inf"),
                                          before_stop=mock.Mock(), try_cut=mock.Mock(), due=mock.Mock(return_value=None))
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()
                self.recorder.stopping_since = None
                item = paper.paper_terms.Entry(str(IID), SimpleNamespace(client_order_id="O-1"), send=mock.Mock(), end=mock.Mock())
                item.reading.changed = []
                item.reading.done.set()
                with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"), \
                        mock.patch.object(paper.paper_terms, "QUEUE", [item]):
                    paper_journal.request_stop(reason)
                    self.recorder.on_stop_timer(None)
                self.assertEqual((item.end.call_count, item.send.call_count), (int(ends), 0))

    def test_a_pause_waits_for_a_bar_or_event_held_for_its_close(self):
        """Session.cut refuses while engine.boundary holds something, so the pause waits for it."""
        self.source.__dict__["_runner_closes"] = {"bars": {MINUTE_NS: [(object(), None)]}, "events": []}
        session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock()), ready=True, refused=None, held=False,
                                  supported=True, saved=None, before_stop=mock.Mock(), try_cut=mock.Mock(),
                                  due=mock.Mock(return_value=None))
        handle = self.recorder.handle
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            paper_journal.request_stop("SIGTERM")
            self.recorder.on_stop_timer(None)
            self.recorder.on_stop_timer(None)
            handle.stop.assert_not_called()
            self.source.__dict__["_runner_closes"]["bars"].clear()
            self.recorder.on_stop_timer(None)
        handle.stop.assert_called_once()

    def test_a_pause_waits_for_a_declared_aggregations_bar_due_now(self):
        """The final cut cannot be published while a bucket ended and its bar has not reached the source
        (engine.paper_session.Session.due): the pause waits for it, within STOP_CANCEL_SECONDS, and then for the bars of a
        minute that closes (Recorder._arriving)."""
        self.arriving.side_effect = [True, False]
        due = mock.Mock(side_effect=["the 15-MINUTE bar of the bucket ending at 12:15 has not reached the source",
                                     None, None])
        session = SimpleNamespace(backend=SimpleNamespace(health=mock.Mock()), ready=True, refused=None, held=False,
                                  supported=True, saved=None, before_stop=mock.Mock(), try_cut=mock.Mock(), due=due)
        handle = self.recorder.handle
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            paper_journal.request_stop("SIGTERM")
            self.recorder.on_stop_timer(None)
            self.recorder.on_stop_timer(None)
            handle.stop.assert_not_called()
            self.recorder.on_stop_timer(None)
            handle.stop.assert_not_called()
            self.recorder.on_stop_timer(None)
        handle.stop.assert_called_once()
        self.cancel.assert_not_called()

    def test_a_pause_waits_out_a_minutes_close_until_its_bars_and_marks_came(self):
        """#6637. Close 10: from a second before it until both contracts have its bar and a MARK after it."""
        second, ms = 10**9, 10**6
        close = 10 * MINUTE_NS
        both = {"BTC": close - ms, "ETH": close - ms}
        marks = {"BTC": (close + second, None), "ETH": (close, None)}
        session = SimpleNamespace(warm_at=5 * MINUTE_NS, ended=frozenset({"GONE"}))
        due = {"BTC": SimpleNamespace(next_funding_ns=close)}
        for name, now, bars, seen, expected, *cadence in (
                ("just before the close", close - second, {}, {}, True),
                ("earlier, nothing came", close - second - 1, {}, {}, False),
                ("no bar yet", close, {**both, "BTC": close - MINUTE_NS - ms}, marks, True),
                ("no mark yet", close + second, both, {**marks, "ETH": (close - 1, None)}, True),
                ("all came", close + second, both, marks, False),
                ("its feed stalled a minute ago", close + second, {**both, "ETH": close - 2 * MINUTE_NS - ms}, marks, False),
                ("delisted", close + second, {**both, "GONE": close - MINUTE_NS - ms}, marks, False),
                ("the settlement at the close not passed yet", close + second, both, marks, True, due),
                ("the next one an hour ahead", close + second, both, marks, False, {
                    "BTC": SimpleNamespace(next_funding_ns=close + 60 * MINUTE_NS)}),
                ("the first close of a start", 6 * MINUTE_NS, {}, {}, True)):
            with self.subTest(name), mock.patch.object(paper_journal, "SESSION", session):
                recorder = SimpleNamespace(instrument_ids=["BTC", "ETH", "GONE"], last_bar=bars, marks=seen, cadence=dict(*cadence))
                self.assertIs(paper_recorder.Recorder._arriving(recorder, now), expected)

    def test_an_order_a_back_filled_bar_cannot_wait_for_is_not_sent(self):
        """engine.paper_session.Session.submitted refused the recovery: the order never reaches the venue."""
        source = SimpleNamespace(_paper_ended=lambda *_, **__: False, _runner_membership=SimpleNamespace(member_at=lambda _: True))
        session = SimpleNamespace(submitted=mock.Mock(return_value="O-1 is a MARKET order"))
        found = SimpleNamespace(is_reduce_only=False)
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_source, "violation", return_value=None):
            self.assertIsNone(paper_source._PaperConfigured.submit_order(source, found))  # type: ignore[arg-type]
        session.submitted.assert_called_once_with(found)
        # Nor does a cancel or a position close the session refuses.
        session = SimpleNamespace(command=mock.Mock(return_value="refused"))
        source._unsent_check = functools.partial(paper_source._PaperConfigured._unsent_check, source)
        with mock.patch.object(paper_journal, "SESSION", session):
            for name, args in (("cancel_order", ("O-1",)), ("cancel_orders", (["O-1"],)),
                               ("cancel_all_orders", (IID,)), ("close_position", (object(),))):
                self.assertIsNone(getattr(paper_source._PaperConfigured, name)(source, *args), name)
        self.assertEqual(session.command.call_args_list, [mock.call("cancel")] * 3 + [mock.call("close")])

    def test_an_entry_waiting_when_the_recovery_is_refused_is_not_sent(self):
        """Once the recovery is refused nothing more is sent (engine.paper_session.Session.submitted): the tick that
        journals the refusal sends no entry whose terms read is done either, nor one that finds the cache dead or a
        contract breached (#5014)."""
        cases = (("an order cannot wait for T", None, None, ["refusal", "entry_not_sent", "stop_requested"]),
                 (None, CacheUnavailable("gone"), None, ["refusal"]),
                 (None, None, ("TRADES_NOT_SERVED", ["R1"]), ["refusal"]),
                 (None, None, "on_bar", []),
                 (None, None, "fill_model", []),
                 (None, None, None, []))
        self.addCleanup(strategy_runtime.clear_failures)
        for why, dead, breach, journalled in cases:
            with self.subTest(why or dead or breach):
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()
                strategy_runtime.clear_failures()
                if raised := breach in ("on_bar", "fill_model"):
                    strategy_runtime.execution_failure(breach, RuntimeError("boom"), self.source)
                session = SimpleNamespace(backend=mock.Mock(**{"health.side_effect": dead}), ready=not why, refused=why,
                                          held=False, supported=True, holding=False, saved={"sources": {}},
                                          callback=nullcontext, try_cut=mock.Mock())
                send = mock.Mock()
                entry = paper.paper_terms.Entry(str(IID), SimpleNamespace(client_order_id="O-1"), send, mock.Mock())
                entry.reading.changed = []
                entry.reading.done.set()
                with mock.patch.object(paper_journal, "SESSION", session), \
                        mock.patch.object(paper_journal, "journal") as journal, \
                        mock.patch.object(paper.paper_terms, "QUEUE", [entry]), \
                        mock.patch.object(paper.strategy_runtime, "breaches", return_value=None if raised else breach), \
                        mock.patch.object(paper.checkpoint, "dirty"):
                    self.recorder.on_stop_timer(None)
                if raised:
                    self.assertEqual(paper_journal.STOP_REASON, [
                        "PAPER_RECORDER_FAILED" if breach == "fill_model" else "PAPER_STRATEGY_FAILED"])
                self.assertEqual([call.args[0] for call in journal.call_args_list], journalled)
                self.assertEqual(send.call_count, 0 if why or dead or breach else 1)

    def test_a_stop_cancels_past_the_gate_on_the_sources_commands(self):
        """A STOP that comes before a refused back-fill's refusal is journalled still cancels: the runner's cancel is
        not the source's (engine.paper_session.Session.command)."""
        self.orders.append(self.working("ACCEPTED"))
        paper_journal.STOP.set()
        paper_journal.STOP_REASON[:] = ["STOP_FILE"]
        session = SimpleNamespace(ready=True, supported=True, held=False, saved={"sources": {}},
                                  refused="an order cannot wait for T",
                                  command=mock.Mock(return_value="an order cannot wait for T"))
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            self.recorder.on_stop_timer(None)
        self.cancel.assert_called_once_with(self.source, IID)
        session.command.assert_not_called()

    def test_a_held_runs_stop_cancels_through_its_holder(self):
        """A holder is the runner's own strategy, not an OrderRules source: the stop cancels through it (the
        unbound OrderRules.cancel_all_orders refuses an instance outside its class)."""
        holder = mock.Mock(spec=paper_source.Holder)
        self.orders.append(self.working("ACCEPTED"))
        paper_journal.STOP.set()
        paper_journal.STOP_REASON[:] = ["HELD_FLAT"]
        session = SimpleNamespace(ready=True, supported=False, held=True, holding=False, saved={"sources": {}},
                                  refused=None)
        with mock.patch.dict(paper.strategy_runtime.STRATEGIES, {str(IID): holder}, clear=True), \
                mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            self.recorder.on_stop_timer(None)
        holder.cancel_all_orders.assert_called_once_with(IID)
        self.cancel.assert_not_called()

    def test_an_explicit_stop_of_an_unstarted_recovery_still_cancels(self):
        session = SimpleNamespace(ready=False, supported=True, saved={"sources": {}})
        with mock.patch.object(paper_journal, "SESSION", session):
            for reason, pausing in (("STOP_FILE", False), ("DURATION", False), ("WARMUP_TIMEOUT", True),
                                    ("SIGTERM", True)):
                paper_journal.STOP_REASON[:] = [reason]
                self.assertEqual(paper_journal.pausing(), pausing, reason)

    def stop(self, session, reason: str = "SIGTERM") -> None:
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            paper_journal.request_stop(reason)
            self.recorder.on_stop_timer(None)
            self.recorder.on_stop_timer(None)

    @staticmethod
    def unprotocolled(**fields):
        return SimpleNamespace(**{"backend": SimpleNamespace(health=mock.Mock()), "ready": True, "refused": None,
                                  "held": False, "holding": False, "supported": False, "saved": None,
                                  "before_stop": mock.Mock(), "try_cut": mock.Mock(),
                                  "due": mock.Mock(return_value=None), **fields})

    def test_a_source_without_the_protocol_pauses_on_sigterm_only_while_it_holds_a_position(self):
        """It is then held after the interruption (engine.paper_session): its stops and targets must not be
        canceled. A flat one cancels its entries and ends as before, so no ACCEPTED entry is left in its seal."""
        # A trailing stop is one a checkpoint cannot hold: that run cancels and ends as before.
        for positions, kind, paused in ((["P-1"], "STOP_MARKET", True), ([], "LIMIT", False),
                                        (["P-1"], "TRAILING_STOP_MARKET", False)):
            with self.subTest(positions=positions, kind=kind):
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()
                self.recorder.stopping_since, self.recorder.handle = None, mock.Mock()
                self.cancel.reset_mock()
                self.orders[:] = [self.working("ACCEPTED", kind)]
                self.positions[:] = positions
                session, handle = self.unprotocolled(), self.recorder.handle
                self.stop(session)
                self.assertEqual(session.holding, paused)
                self.assertEqual(self.cancel.called, not paused)
                self.assertEqual(session.before_stop.called, paused)
                self.assertEqual(handle.stop.called, paused, "a cancel waits for its answers before the stop")
        for reason in ("STOP_FILE", "DURATION"):
            with self.subTest(reason=reason), mock.patch.object(paper_journal, "SESSION", self.unprotocolled(holding=True)):
                paper_journal.STOP_REASON[:] = [reason]
                self.assertFalse(paper_journal.pausing(), "the user's stop and the duration cancel")
        # The duration counts from the run's start, which a resumed process keeps: a resume started an hour after
        # the start of a half-hour run stops at once, not half an hour later.
        with tempfile.TemporaryDirectory() as name, mock.patch.object(paper_journal, "STOP", threading.Event()), \
                mock.patch.object(paper_journal, "STOP_REASON", []):
            watched = threading.Thread(target=paper_recorder.watch, daemon=True,
                                       args=(SimpleNamespace(duration_seconds=1800, output=Path(name)), time.time_ns() - 3600 * 10**9))
            watched.start()
            watched.join(5)
            self.assertEqual(paper_journal.STOP_REASON, ["DURATION"])

    def test_a_held_pause_whose_last_position_closes_while_it_waits_cancels_what_is_left(self):
        """Its cut needs an open position, so it would end with the entry and the target still working: once flat it
        cancels them and stops as a flat stop does, publishing no checkpoint."""
        self.orders[:] = [self.working("ACCEPTED", "LIMIT"), self.working("SUBMITTED")]
        self.positions[:] = ["P-1"]
        session = self.unprotocolled()
        handle = self.recorder.handle
        self.stop(session)
        self.assertTrue(session.holding)
        self.cancel.assert_not_called()
        self.positions.clear()  # the stop filled while the pause waited for the order in flight
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            self.recorder.on_stop_timer(None)
            self.assertFalse(session.holding)
            self.assertFalse(paper_journal.pausing())
            self.cancel.assert_called_once_with(self.source, IID)
            self.recorder.on_stop_timer(None)
            handle.stop.assert_not_called()  # the cancels have not been answered
            self.orders.clear()
            self.recorder.on_stop_timer(None)
        handle.stop.assert_called_once()
        session.before_stop.assert_not_called()

    def test_a_held_run_ends_once_flat_and_cancels_what_is_left(self):
        session = self.unprotocolled(held=True, saved={"sources": {}})
        self.positions[:] = ["P-1"]
        with mock.patch.object(paper_journal, "SESSION", session), mock.patch.object(paper_journal, "journal"):
            self.recorder.on_stop_timer(None)
            self.assertFalse(paper_journal.STOP.is_set())
            session.try_cut.assert_called_once()
            self.positions.clear()
            self.recorder.on_stop_timer(None)
            self.assertEqual(paper_journal.STOP_REASON, ["HELD_FLAT"])
            handle = self.recorder.handle
            self.recorder.on_stop_timer(None)
            self.recorder.on_stop_timer(None)
        self.cancel.assert_called_once_with(self.source, IID)
        session.before_stop.assert_not_called()
        handle.stop.assert_called_once()
        # Another SIGTERM while held pauses it again.
        paper_journal.STOP.clear()
        paper_journal.STOP_REASON.clear()
        self.recorder.stopping_since, self.recorder.handle = None, mock.Mock()
        self.cancel.reset_mock()
        self.positions[:] = ["P-1"]
        self.stop(session)
        self.cancel.assert_not_called()
        session.before_stop.assert_called_once()


class HolderTests(unittest.TestCase):
    """A held start builds no source: a holder per contract under the source's strategy ID reads the interruption,
    joins the start barrier and withdraws the entries it inherits, leaving every reduce-only order working."""

    def setUp(self):
        self.addCleanup(paper.strategy_runtime.STRATEGIES.clear)
        self.inputs = paper_source.PaperInputs(str(IID), DAY, "R1-BTCUSDT", None, DAY, None, None, None)  # type: ignore[arg-type]
        self.orders: list = []
        self.clock = mock.Mock(timestamp_ns=mock.Mock(return_value=DAY))
        instrument = SimpleNamespace(price_precision=1, size_precision=3)
        cache = SimpleNamespace(orders_open=lambda: list(self.orders), instrument=lambda _: instrument)
        for patcher in (mock.patch.object(paper_source.Holder, "cache", new_callable=mock.PropertyMock, return_value=cache,
                                          create=True),
                        mock.patch.object(paper_source.Holder, "clock", new_callable=mock.PropertyMock,
                                          return_value=self.clock, create=True),
                        mock.patch.object(paper.checkpoint, "dirty")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def session(self, working: set):
        return SimpleNamespace(working=working, warm_at=DAY, start=mock.Mock(), read_downtime=mock.Mock(),
                               callback=nullcontext, backend=SimpleNamespace(output=Path("out")))

    def test_a_holder_takes_the_sources_identity_and_registers_for_the_stop(self):
        holder = paper_source.Holder(self.inputs, "http://proxy")
        self.assertEqual(str(holder.strategy_id), "R1-BTCUSDT")
        self.assertEqual(holder.config.oms_type, paper.OmsType.HEDGING)
        self.assertIs(paper.strategy_runtime.STRATEGIES[str(IID)], holder)
        self.assertEqual(holder._paper_held, [])

    def test_a_contract_with_restored_orders_reads_the_interruption_at_t_before_it_joins_the_start(self):
        holder = paper_source.Holder(self.inputs, "http://proxy")
        session = self.session({str(IID)})
        with mock.patch.object(paper_journal, "SESSION", session):
            holder.on_start()
            self.clock.set_time_alert_ns.assert_called_once_with("held-read", DAY + paper.warmup_venue.SETTLE_NS,
                                                                 holder._held_read)
            holder._held_read()
            holder._paper_reader.join(5)
            holder._held_wait()
        session.read_downtime.assert_called_once_with(str(IID), DAY, (1, 3), "http://proxy")
        self.clock.cancel_timer.assert_called_once_with("held-read-wait")
        session.start.assert_called_once_with(holder._held_begin)
        other = self.session(set())
        with mock.patch.object(paper_journal, "SESSION", other):
            holder.on_start()
        other.start.assert_called_once_with(holder._held_begin)
        other.read_downtime.assert_not_called()

    def test_the_held_start_withdraws_the_inherited_entries_of_its_contract_only(self):
        holder = paper_source.Holder(self.inputs)
        holder.cancel_order = mock.Mock()
        self.orders[:] = [SimpleNamespace(instrument_id=IID, is_reduce_only=False, client_order_id="entry"),
                          SimpleNamespace(instrument_id=IID, is_reduce_only=True, client_order_id="stop"),
                          SimpleNamespace(instrument_id="ETHUSDT-PERP.BINANCE", is_reduce_only=False,
                                          client_order_id="other")]
        holder._held_begin()
        holder.cancel_order.assert_called_once_with("entry")


class InterruptionReadTests(unittest.TestCase):
    def test_a_recovery_reads_the_interruption_on_the_warm_up_reader_even_without_a_warm_up_request(self):
        from engine import history, order_rules
        self.addCleanup(history.clear)
        self.addCleanup(order_rules.WARMING.discard, "R1-BTCUSDT")
        self.addCleanup(order_rules.CONTRACTS.pop, "R1-BTCUSDT", None)
        at = DAY + 10 * MINUTE_NS
        fetch = mock.Mock(return_value=([], [], []))
        source = warmup_venue.Warming()
        warmup_venue.Warming._warming_setup(source, "R1-BTCUSDT", IID, at, (), 0, fetch, reads=True)
        state = history.STATES["R1-BTCUSDT"]
        clock = mock.Mock(timestamp_ns=mock.Mock(return_value=at - MINUTE_NS))
        source._warming_state, source._warming_clock = (lambda: state), (lambda: clock)  # type: ignore[method-assign]
        source._warming_request = mock.Mock()  # type: ignore[method-assign]
        source.on_start()
        self.assertEqual(clock.set_time_alert_ns.call_args_list,
                         [mock.call("runner-warmup-prime", at - warmup_venue.PRIME_LEAD_NS, source._warming_prime),
                          mock.call("runner-warmup-follow", at + warmup_venue.FOLLOW_NS, source._warming_follow),
                          mock.call("runner-warmup", at + warmup_venue.SETTLE_NS, source._warming_go)])
        instrument = SimpleNamespace(price_precision=1, size_precision=3)
        cache = SimpleNamespace(__get__=lambda *_: SimpleNamespace(instrument=lambda _: instrument))
        with (mock.patch.object(warmup_venue, "Strategy", SimpleNamespace(cache=cache)),
              mock.patch.object(history, "ACTORS", [mock.Mock()])):
            source._warming_go()
        state["thread"].exception(READ_WAIT_S)
        fetch.assert_called_once_with(IID, at, (), (1, 3), funding=0, follow=False, since={})

        # Only a contract holding a restored working order reads them (engine.paper.build_node sets `working`).
        for working, reads in ((set(), False), ({str(IID)}, True)):
            session = SimpleNamespace(saved={"sources": {}}, working=working, read_downtime=mock.Mock(),
                                      ended=frozenset({str(IID)} if reads else ()))
            with mock.patch.object(paper.warmup_read, "fetch", return_value=([], [], [])) as read:
                paper_source.fetch_at(IID, at, (), (1, 3), catalog=Path("c"), proxy_url="http://proxy", session=session,
                               funding=0, follow=False)
            read.assert_called_once_with(IID, at, (), (1, 3), Path("c"), "http://proxy", ended=reads, funding=0, follow=False)
            self.assertEqual(session.read_downtime.call_args_list,
                             [mock.call(IID, at, (1, 3), "http://proxy")] if reads else [])


class CredentialTests(unittest.TestCase):
    def test_credential_names_are_found_by_name(self):
        environ = {"BINANCE_API_KEY": "x", "OKX_SECRET": "x", "MY_API_SECRET": "x", "PATH": "/bin", "HOME": "/h"}
        self.assertEqual(paper.credential_names(environ), ["BINANCE_API_KEY", "MY_API_SECRET", "OKX_SECRET"])

    def test_the_runner_refuses_to_start_with_a_credential_in_its_environment(self):
        with mock.patch.dict("os.environ", {"BINANCE_API_SECRET": "never-read"}), \
                mock.patch.object(paper, "parse"), mock.patch.object(paper, "_main", side_effect=AssertionError("ran")):
            raised = refused(paper.main, [], error=Refusal)
        self.assertEqual(raised.code, "PAPER_CREDENTIALS_PRESENT")
        self.assertNotIn("never-read", str(raised))
        # Reading the runner's help starts no run: it answers in a shell holding a research key named like one.
        with mock.patch.dict("os.environ", {"FRED_API_KEY": "x"}), redirect_stdout(io.StringIO()) as out:
            answered = refused(paper.main, ["--help"], error=(SystemExit, Refusal))
        self.assertEqual(getattr(answered, "code", None), 0, answered)
        self.assertIn("--strategy-file", out.getvalue())


class Reassigned(Strategy):
    """Text and runtime disagree: the first assignment is 0, the one Python keeps is 1."""
    PAPER_RECOVERY = 0
    PAPER_RECOVERY = 1  # noqa: PIE794

    def on_save(self):
        return {}

    def on_load(self, state):
        pass


class StartedTests(unittest.TestCase):
    def test_a_new_run_journals_its_runners_protocol_verdict_on_the_started_line(self):
        """The page and paper compare read `recovery_declared` from the `started` line (user 2026-11-18): the runner's
        own verdict (engine.recovery.declares_recovery), not the source text."""
        for cls, expected in ((Reassigned, True), (Strategy, False)):
            with self.subTest(cls=cls.__name__), tempfile.TemporaryDirectory() as name:
                root = Path(name)
                (root / "terms.json").write_text("{}")
                (root / "recovery.json").write_text('{"identity": "i"}')
                args = SimpleNamespace(symbols=["BTCUSDT"], output=root, strategy_file=root / "strategy.py",
                                       strategy_class=cls.__name__, strategy_sha256="x", universe=root / "u.json",
                                       terms=root / "terms.json", proxy_url=None, left_out=["ETHUSDT=SETTLING"])
                written = mock.Mock(failure=None)
                backend = mock.Mock(output=root, restored=None, **{"state.return_value": None})
                with mock.patch.object(paper_journal, "JOURNAL", None), mock.patch.object(paper_journal, "SESSION", None), \
                        mock.patch.object(paper, "NativeCache", return_value=backend) as native, \
                        mock.patch.object(paper, "load_strategy", return_value=SimpleNamespace(strategy_class=cls, warmup=(), funding=0, metrics="5-MINUTE")), \
                        mock.patch.object(paper, "read_universe"), \
                        mock.patch.object(paper, "strategy_metadata", return_value={"strategy_entry_class": "S"}), \
                        mock.patch.object(paper_journal, "Journal", return_value=written), \
                        mock.patch.object(paper, "plan", side_effect=StopIteration), \
                        self.assertRaises(StopIteration):
                    paper._main(args)
                native.assert_called_once_with(root, "i", paper.ACCOUNT_CONTRACT["trader_id"])
                backend.close.assert_called_once_with()
                started = next(call for call in written.write.call_args_list if call.args[0] == "started")
                self.assertIs(started.kwargs["recovery_declared"], expected)
                self.assertEqual(started.kwargs["strategy_entry_class"], "S")
                # What the start left out as not trading on Binance (#6322), named for the page.
                left = [call.kwargs for call in written.write.call_args_list if call.args[0] == "instrument_status"]
                self.assertEqual([(line["instrument_id"], line["status"]) for line in left],
                                 [("ETHUSDT-PERP.BINANCE", "SETTLING on Binance at the start: left out of the run")])

    def test_a_resumed_run_knows_which_of_its_contracts_binance_says_stopped_trading(self):
        rows = [{"symbol": "AAAUSDT", "status": "TRADING"}, {"symbol": "BBBUSDT", "status": "SETTLING"}, {"symbol": "CCCUSDT"}]
        dated = [{"symbol": "BBBUSDT", "status": "SETTLING", "contractType": "PERPETUAL", "deliveryDate": 1_790_000_000_000}]
        for found, expected in ((rows, {"BBBUSDT-PERP.BINANCE": None}), (OSError("no network"), None),
                                (dated, {"BBBUSDT-PERP.BINANCE": 1_790_000_000_000 * 10**6})):
            with self.subTest(expected=expected), mock.patch.object(klines, "contracts", side_effect=[found]):
                self.assertEqual(paper.stopped_trading(["AAAUSDT", "BBBUSDT", "CCCUSDT", "DDDUSDT"], None), expected)

    def test_a_resumed_run_waits_for_nothing_of_a_contract_that_stopped_trading(self):
        """#6322: the checkpoint's passed settlement held the run, and the warm-up and the cut waited for the rest."""
        iid = "BBBUSDT-PERP.BINANCE"
        saved = {"started_ns": 1, "input_start_ns": 1, "cut_ns": 10, "recorder": {"funding": {iid: 9}}, "sources": {
            iid: {"cadence": {iid: {"mark_minute": 1, "next_funding_ns": 9}}}}}
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "terms.json").write_text("{}")
            (root / "recovery.json").write_text('{"identity": "i"}')
            (root / "events.jsonl").write_text("")
            args = SimpleNamespace(symbols=["AAAUSDT", "BBBUSDT"], output=root, strategy_file=root / "strategy.py",
                                   strategy_class="S", strategy_sha256="x", universe=root / "u.json",
                                   terms=root / "terms.json", proxy_url=None, left_out=[])
            backend = mock.Mock(output=root, **{"state.return_value": saved, "accounts.return_value": {}})
            loaded = SimpleNamespace(strategy_class=Reassigned, warmup=(), funding=0, metrics="5-MINUTE")
            with mock.patch.object(paper_journal, "JOURNAL", None), mock.patch.object(paper_journal, "SESSION", None), \
                    mock.patch.object(paper, "NativeCache", return_value=backend), \
                    mock.patch.object(paper, "load_strategy", return_value=loaded), \
                    mock.patch.object(paper, "read_universe"), mock.patch.object(paper, "strategy_metadata", return_value={}), \
                    mock.patch.object(klines, "contracts", return_value=[{"symbol": "BBBUSDT", "status": "SETTLING"}]), \
                    mock.patch.object(paper, "plan", side_effect=StopIteration) as plan, \
                    self.assertRaises(StopIteration):
                paper._run(args)
        session = plan.call_args.kwargs["fetch"].keywords["session"]
        self.assertEqual((plan.call_args.args[0], session.ended, session.paused, session.fallen),
                         (["AAAUSDT", "BBBUSDT"], {iid}, {iid}, None))

    def test_a_resumed_run_keeps_the_pauses_summary_until_its_node_runs(self):
        """#6583: a run killed later writes none, and its seal took the pause's end for its own; a resume refused before
        its node runs traded nothing, so there the pause's end is the run's."""
        class HeldSession(paper.Session):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.fallen = "a gap"
        saved = {"started_ns": 1, "input_start_ns": 1, "cut_ns": 10, "recorder": {"funding": {}}, "sources": {}}
        for refusal in (None, Refusal("PAPER_NOT_IN_UNIVERSE", "BTCUSDT is not in the universe at T")):
            with self.subTest(refusal=refusal), tempfile.TemporaryDirectory() as name:
                root = Path(name)
                (root / "terms.json").write_text('{"BTCUSDT": {}}')
                (root / "recovery.json").write_text('{"identity": "i"}')
                (root / "events.jsonl").write_text("")
                (root / "summary.json").write_text("the pause's")
                (root / "reports").mkdir()
                args = SimpleNamespace(symbols=["BTCUSDT"], output=root, strategy_file=root / "strategy.py", leverage="3",
                                       strategy_class="S", strategy_sha256="x", universe=root / "u.json", maker_fee="0",
                                       taker_fee="0", terms=root / "terms.json", proxy_url=None, left_out=[])
                backend = mock.Mock(output=root, **{"state.return_value": saved, "accounts.return_value": {}})
                loaded = SimpleNamespace(strategy_class=Reassigned, warmup=(), funding=0, metrics="5-MINUTE")
                found, node, recorder = [], mock.Mock(), mock.Mock()
                node.run.side_effect = lambda: found.append(((root / "summary.json").exists(), (root / "reports").exists()))
                with mock.patch.object(paper_journal, "JOURNAL", None), mock.patch.object(paper_journal, "SESSION", None), \
                        mock.patch.object(paper, "NativeCache", return_value=backend), \
                        mock.patch.object(paper, "load_strategy", return_value=loaded), \
                        mock.patch.object(paper, "read_universe"), mock.patch.object(paper, "strategy_metadata", return_value={}), \
                        mock.patch.object(paper, "stopped_trading", return_value=None), mock.patch.object(paper, "plan"), \
                        mock.patch.object(paper, "build_node", return_value=(node, recorder), side_effect=refusal), \
                        mock.patch.object(paper, "watch"), mock.patch.object(paper, "Session", HeldSession), mock.patch.object(paper, "KlineEvents"), \
                        mock.patch.object(paper, "summary", return_value={"stop_reason": "STOP"}), \
                        mock.patch.object(paper_journal, "pausing", return_value=True), \
                        mock.patch.object(paper_journal, "STOP_REASON", ["SIGTERM"]), \
                        mock.patch.object(paper, "record_missed", side_effect=lambda *_: found.append("missed")), \
                        mock.patch.object(paper, "write_native_reports", side_effect=lambda *_: found.append("reports")), \
                        mock.patch.object(paper.Session, "final_cut", side_effect=lambda *_, **__: found.append("cut")):
                    if refusal:
                        refused(paper._main, args, error=Refusal)
                        self.assertEqual((found, (root / "summary.json").read_text()), ([], "the pause's"))
                    else:
                        paper._main(args)
                        self.assertEqual(found, [(False, True), "missed", "reports", "cut"])  # #6636: the cut knows what was missed
                        self.assertIs(recorder.delisting.told, True)
                # #6916: which contracts still trade was not read; never between `resumed` and a held run's refusal.
                kinds = [json.loads(line)["kind"] for line in (root / "events.jsonl").read_text().splitlines()]
                self.assertEqual(kinds[:3], ["resumed", "refusal", "contracts_unread"])
                backend.retain_attempt.assert_called_once_with()

    def test_a_run_without_its_recovery_binding_is_refused(self):
        """paper.recovery.bind writes `recovery.json` before every start; without it no account is made."""
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            args = SimpleNamespace(symbols=["BTCUSDT"], output=root, strategy_file=root / "strategy.py",
                                   strategy_class="S", strategy_sha256="x", universe=root / "u.json")
            with mock.patch.object(paper, "load_strategy"), mock.patch.object(paper, "read_universe"), \
                    mock.patch.object(paper, "NativeCache") as native:
                caught = refused(paper._main, args, error=Refusal)
            self.assertEqual(caught.code, "PAPER_RECOVERY_UNAVAILABLE")
            native.assert_not_called()
            # A new run's refusal is journalled, so the daemon seals it (#4163); nothing else is written.
            self.assertEqual(list(root.iterdir()), [root / "events.jsonl"])
            self.assertEqual([line["kind"] for line in run_journal.journal_lines(
                (root / "events.jsonl").read_bytes())[0]], ["refusal"])


class LoadRefusalTests(unittest.TestCase):
    def refused(self, root: Path, declared: bytes = b"import os\n") -> Refusal:
        source = b"import os\n"
        (root / "strategy.py").write_bytes(source)
        args = SimpleNamespace(symbols=["BTCUSDT"], output=root / "out", strategy_file=root / "strategy.py",
                               strategy_class="S", strategy_sha256=hashlib.sha256(declared).hexdigest())
        with mock.patch.object(paper_journal, "JOURNAL", None):
            return refused(paper._main, args, error=Refusal)

    def test_a_source_refused_at_load_is_journaled_and_seals_complete_with_its_code(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            self.assertEqual(self.refused(root).code, "SOURCE_REACH")
            journal = root / "out" / "events.jsonl"
            lines, _ = run_journal.journal_lines(journal.read_bytes() if journal.is_file() else b"")
        row = {"paper_id": 1, "source_sha256": "a" * 64, "config": {}}
        found = run_journal.readings(row, lines, 0, None, 2, None)
        self.assertEqual((found["status"], found["reasons"]),
                         ("complete", ["REFUSED:SOURCE_REACH", "RUNNER_EXIT_NONZERO", "SUMMARY_MISSING"]))
        self.assertEqual([line["kind"] for line in lines], ["refusal"])
        self.assertIn("import os", lines[0]["reason"])

    def test_bytes_that_are_not_the_declared_source_leave_no_journal(self):
        with tempfile.TemporaryDirectory() as name:
            self.assertEqual(self.refused(Path(name), declared=b"other").code, "CONTENT_HASH_MISMATCH")
            self.assertFalse((Path(name) / "out" / "events.jsonl").exists())

    def test_a_resumed_runs_journal_stays_as_its_checkpoint_binds_it(self):
        with tempfile.TemporaryDirectory() as name:
            journal = Path(name) / "out" / "events.jsonl"
            journal.parent.mkdir()
            journal.write_bytes(b'{"kind": "started", "wall_ns": 1}\n')
            self.refused(Path(name))
            self.assertEqual(journal.read_bytes(), b'{"kind": "started", "wall_ns": 1}\n')


    def test_every_refusal_before_the_node_runs_is_journalled(self):
        """#4163: a refusal after the journal opened (plan, build_node) or, for a new run, before it (the universe,
        the recovery binding, the native cache) left no `refusal` line: the seal read no REFUSED:<code> and the
        daemon took the summary-less run for an interruption to resume."""
        refusal = Refusal("PAPER_NOT_IN_UNIVERSE", "BTCUSDT is not in the universe at T")
        for step in ("read_universe", "plan"):
            with self.subTest(step=step), tempfile.TemporaryDirectory() as name:
                root = Path(name)
                (root / "terms.json").write_text("{}")
                (root / "recovery.json").write_text('{"identity": "i"}')
                args = SimpleNamespace(symbols=["BTCUSDT"], output=root / "out", strategy_file=root / "strategy.py",
                                       strategy_class="S", strategy_sha256="x", universe=root / "u.json",
                                       terms=root / "terms.json", proxy_url=None, left_out=[])
                backend = mock.Mock(output=args.output, restored=None, **{"state.return_value": None})
                with mock.patch.object(paper_journal, "JOURNAL", None), mock.patch.object(paper_journal, "SESSION", None), \
                        mock.patch.object(paper, "NativeCache", return_value=backend), \
                        mock.patch.object(paper, "load_strategy",
                                          return_value=SimpleNamespace(strategy_class=Strategy, warmup=(), metrics="5-MINUTE")), \
                        mock.patch.object(paper, "read_universe", side_effect=refusal if step == "read_universe" else None), \
                        mock.patch.object(paper.warmup_read, "preread_source"), \
                        mock.patch.object(paper, "strategy_metadata", return_value={}), \
                        mock.patch.object(paper, "plan", side_effect=refusal):
                    self.assertIs(refused(paper._main, args, error=Refusal), refusal)
                lines, _ = run_journal.journal_lines((args.output / "events.jsonl").read_bytes())
                self.assertEqual(lines[-1]["kind"], "refusal")
                self.assertEqual(lines[-1]["code"], "PAPER_NOT_IN_UNIVERSE")
                found = run_journal.readings({"paper_id": 1, "source_sha256": "a" * 64, "config": {}}, lines, 0, None,
                                             2, None)
                self.assertIn("REFUSED:PAPER_NOT_IN_UNIVERSE", found["reasons"])


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        paper_start(self)

    def test_a_minutes_snapshot_values_its_positions_at_that_minutes_last_mark(self):
        """The first mark of the next minute triggers the snapshot; the minute is valued at the mark before it, as a
        replay values the minute at its MARK bar's close (audit runs 52 to 54: 0.004 BTC at 63,813.67, the next
        minute's first mark, instead of 63,819.52, the minute's last)."""
        recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        from nautilus_trader.model import PositionSide
        position = SimpleNamespace(id="P-1", instrument_id=IID, quantity=Quantity.from_str("2"), side=PositionSide.LONG,
                                   avg_px_open=Decimal(100),
                                   realized_pnl="0 USDT",
                                   unrealized_pnl=lambda price: f"{(price.as_decimal() - 100) * 2} USDT")
        cache = SimpleNamespace(account_for_venue=lambda venue: None, positions_open=lambda: [position],
                                orders_open=list)
        with mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock, return_value=cache), \
                mock.patch.object(paper_journal, "journal") as journal:
            for at, price in ((DAY, "100.0"), (DAY + 59 * 10**9, "101.0"), (DAY + MINUTE_NS, "105.0")):
                recorder.on_mark_price(MarkPriceUpdate(IID, Price.from_str(price), at, at))
        snapshots = [call.kwargs for call in journal.call_args_list if call.args[0] == "snapshot"]
        self.assertEqual([(item["minute_ns"], item["unrealized_pnl"]) for item in snapshots], [(DAY, "2.00000000")])


    def test_a_settlement_row_has_the_mark_before_it_and_exact_quantities(self):
        """#5171: a feed back 781 s after a settlement journalled the MARK of the reconnect as the settlement's and the
        float signed_qty of a position built from 0.1 and 0.2 (0.30000000000000004); the snapshot as well."""
        from nautilus_trader.model import PositionSide
        settlement = DAY + 8 * 3600 * 10**9
        recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        position = SimpleNamespace(id="P-1", instrument_id=IID, signed_qty=0.1 + 0.2, quantity=Quantity.from_str("0.300"),
                                   side=PositionSide.SHORT, avg_px_open=Decimal(100), realized_pnl="0 USDT",
                                   unrealized_pnl=lambda price: "0 USDT")
        cache = SimpleNamespace(account_for_venue=lambda venue: None, orders_open=list,
                                positions_open=lambda instrument_id=None: [position])
        with mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock, return_value=cache), \
                mock.patch.object(Cadence, "published", None), mock.patch.object(paper_journal, "market") as journal:
            recorder.on_mark_price(MarkPriceUpdate(IID, Price.from_str("100.0"), settlement - 30 * 10**9,
                                                   settlement - 30 * 10**9))
            recorder.on_funding_rate(estimate(settlement - 20 * 10**9, settlement))
            for at in (settlement + 781 * 10**9, settlement + 781 * 10**9 + MINUTE_NS):
                recorder.on_mark_price(MarkPriceUpdate(IID, Price.from_str("105.0"), at, at))
            recorder.on_funding_rate(estimate(settlement + 782 * 10**9, settlement + 8 * 3600 * 10**9))
        [row] = [call.kwargs for call in journal.call_args_list if call.args[0] == "funding_settlement"]
        self.assertEqual((row["mark"], row["mark_ts"], row["positions"]),
                         ("100.0", settlement - 30 * 10**9, [{"position_id": "P-1", "signed_qty": "-0.300"}]))
        with mock.patch.object(paper_journal, "journal"), mock.patch.object(paper_journal, "JOURNAL") as state:
            with mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock,
                                   return_value=cache):
                recorder._snapshot()
        self.assertEqual(state.state.call_args.args[0]["positions"][0]["signed_qty"], "-0.300")
        # a resumed run silent until after the settlement settles at its restored MARK
        resumed = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {}))
        paper_session.Session.restore_recorder(SimpleNamespace(held=False, last_bar={}, saved={"recorder": {
            "minute": None, "marks": {str(IID): [settlement - 120 * 10**9, "99.0"]}, "funding": {str(IID): settlement}}}),
            resumed)
        with mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock, return_value=cache), \
                mock.patch.object(Cadence, "published", None), mock.patch.object(paper_journal, "market") as journal:
            resumed.on_mark_price(MarkPriceUpdate(IID, Price.from_str("105.0"), settlement + 781 * 10**9,
                                                  settlement + 781 * 10**9))
            resumed.on_funding_rate(estimate(settlement + 782 * 10**9, settlement + 8 * 3600 * 10**9))
        [row] = [call.kwargs for call in journal.call_args_list if call.args[0] == "funding_settlement"]
        self.assertEqual((row["mark"], row["mark_ts"]), ("99.0", settlement - 120 * 10**9))

class CadenceTests(unittest.TestCase):
    def test_the_strategy_gets_the_first_mark_of_each_minute(self):
        cadence = Cadence()
        stamps = [DAY + 1_000_000, DAY + 2_000_000_000, DAY + MINUTE_NS, DAY + MINUTE_NS + 5, DAY + 3 * MINUTE_NS]
        self.assertEqual([cadence.mark(mark(ts)) for ts in stamps], [True, False, True, False, True])

    def test_a_delisted_contract_gives_the_settlement_before_its_delisting_and_waits_for_none_after(self):
        """#6390: Binance goes on naming the next one, which never comes and would hold back every checkpoint."""
        settlement, stopped, following = (DAY + hours * 3600 * 10**9 for hours in (8, 9, 16))
        update = lambda at, named: FundingRateUpdate(IID, Decimal("0.0001"), at, at, None, named)  # noqa: E731
        cadence = Cadence()
        cadence.funding(update(DAY, settlement))
        cadence.end(stopped)
        self.assertEqual(cadence.next_funding_ns, settlement)
        self.assertEqual([item.ts_event for item in cadence.funding(update(settlement + 3, following))], [settlement])
        self.assertIsNone(cadence.next_funding_ns)
        self.assertEqual(cadence.funding(update(following + 3, following + 1)), [])

    def test_each_contract_an_instance_follows_has_its_own_cadence(self):
        """#3657: one cadence passed the first contract's MARK of a minute and its settlement, and dropped the others'."""
        other = InstrumentId.from_str("ETHUSDT-PERP.BINANCE")
        settlement, following = DAY + 8 * 3600 * 10**9, DAY + 16 * 3600 * 10**9
        instance, passed, skipped = SimpleNamespace(cadences={}), [], []

        def callback(name):
            return Cadence.wrap(name, "cadences", lambda _, update, __: passed.append(update.instrument_id),
                                skipped.append)
        for at in (DAY, DAY + 1):  # both contracts' first MARK of the minute, then a second one
            for iid in (IID, other):
                callback("on_mark_price")(instance, MarkPriceUpdate(iid, Price.from_str("100.0"), at, at))
        self.assertEqual((passed, len(skipped)), ([IID, other], 2))
        passed.clear()
        for at, named in ((DAY + 2, settlement), (settlement + 3, following)):
            for iid in (IID, other):
                callback("on_funding_rate")(instance, FundingRateUpdate(iid, Decimal("0.0001"), at, at, None, named))
        self.assertEqual(passed, [IID, other])

    def test_one_funding_update_per_settlement_stamped_at_the_settlement(self):
        cadence = Cadence()
        settlement, following = DAY + 8 * 3600 * 10**9, DAY + 16 * 3600 * 10**9
        self.assertEqual([], cadence.funding(estimate(DAY + 1, settlement)))
        self.assertEqual([], cadence.funding(estimate(DAY + 2, settlement)))
        # #4224: an estimate whose next funding time Binance sent as 0 (Nautilus: None) does not forget the settlement
        self.assertEqual([], cadence.funding(estimate(DAY + 3, None)))
        # the first estimate within a minute of the settlement carries the settled rate: nothing is read
        with mock.patch.object(Cadence, "published", mock.Mock(side_effect=AssertionError("read"))):
            [settled] = cadence.funding(estimate(settlement + 59 * 10**9, following, "0.0002"))
        self.assertEqual([], cadence.funding(estimate(settlement + 60 * 10**9, following)))
        self.assertEqual((settled.ts_event, settled.ts_init, settled.next_funding_ns, settled.rate),
                         (settlement, settlement + 59 * 10**9, settlement, Decimal("0.0002")))

    def test_a_settlement_binance_moves_later_before_it_is_due_is_not_one(self):
        """Binance lengthens a funding interval (1 to 4 hours for HOTUSDT after 2026-11-12 20:00, its funding info
        updated at 20:01): an estimate naming 21:00, the old interval's next, followed before 21:00 by ones naming
        00:00 is no settlement at 21:00, and the replay streams none; the next is 00:00's."""
        hour = 3600 * 10**9
        cadence = Cadence()
        self.assertEqual([], cadence.funding(estimate(DAY + 19 * hour + 5, DAY + 20 * hour)))
        [settled] = cadence.funding(estimate(DAY + 20 * hour + 3, DAY + 21 * hour))
        self.assertEqual(settled.ts_event, DAY + 20 * hour)
        self.assertEqual([], cadence.funding(estimate(DAY + 20 * hour + MINUTE_NS, DAY + 24 * hour)))
        self.assertEqual([], cadence.funding(estimate(DAY + 23 * hour, DAY + 24 * hour)))
        [settled] = cadence.funding(estimate(DAY + 24 * hour + 4, DAY + 28 * hour))
        self.assertEqual(settled.ts_event, DAY + 24 * hour)


    def test_a_feed_gap_past_two_settlements_gives_each_with_its_published_rate(self):
        """#4532: a 1-hour contract's feed silent 70 minutes past 00:00 named 00:00 before the gap and 02:00 after it;
        the replay streams 00:00's and 01:00's settlements at the rates Binance published. So it does when Binance
        moved the contract to 4 hours after 01:00 (the update names 04:00). A settlement the history does not list yet
        has the stream's rate, the one named before the gap the last estimate before it (#5171)."""
        hour, settlement = 3600 * 10**9, 1767225600 * 10**9  # 2026-01-01 00:00 UTC
        published = ((0, "0.00030000"), (1, "0.00020000"))
        for hours, listed, expected in ((1, published, ("0.0003", "0.0002")), (4, published, ("0.0003", "0.0002")),
                                        (1, published[1:], ("0.0001", "0.0002")), (1, published[:1], ("0.0003", "0.0005"))):
            with self.subTest(hours=hours, listed=listed):
                def get(url, _proxy, hours=hours, listed=listed):
                    if "fundingInfo" in url:
                        return [{"symbol": "BTCUSDT", "fundingIntervalHours": hours}]
                    return [{"symbol": "BTCUSDT", "fundingTime": (settlement + hour * n) // 10**6 + 4, "fundingRate": rate}
                            for n, rate in listed]
                cadence = Cadence()
                with mock.patch.object(Cadence, "published",
                                       functools.partial(warmup_read.published_settlements, proxy_url=None, get=get)):
                    self.assertEqual([], cadence.funding(estimate(settlement - 5 * MINUTE_NS, settlement)))
                    passed = cadence.funding(estimate(settlement + 70 * MINUTE_NS, settlement + (1 + hours) * hour,
                                                      "0.0005"))
                    self.assertEqual([], cadence.funding(estimate(settlement + 71 * MINUTE_NS,
                                                                  settlement + (1 + hours) * hour)))
                history.clear()
                self.assertEqual([(update.ts_event, update.next_funding_ns, update.rate) for update in passed],
                                 [(settlement + n * hour, settlement + n * hour, Decimal(rate))
                                  for n, rate in enumerate(expected)])


    def test_a_feed_gap_under_an_hour_across_a_settlement_gives_its_published_rate(self):
        """#5171: the feed silent 13 minutes across 00:00 gave 00:00's settlement the rate of the next window's first
        estimate (-0.009) instead of the rate Binance settled (-0.005), the strategy's callback included. Read like a
        longer gap's, through one sweep for every contract the reconnect brings; a settlement the history does not list
        yet has the last estimate before it."""
        settlement, other = 1767225600 * 10**9, InstrumentId.from_str("ETHUSDT-PERP.BINANCE")
        for listed, expected in ((True, "-0.005"), (False, "-0.004")):
            with self.subTest(listed=listed):
                urls = []

                def get(url, _proxy, listed=listed):
                    urls.append(url)
                    if "fundingInfo" in url:
                        return [{"symbol": name, "fundingIntervalHours": 1} for name in ("BTCUSDT", "ETHUSDT")]
                    return [{"symbol": name, "fundingTime": settlement // 10**6 + 4, "fundingRate": "-0.00500000"}
                            for name in ("BTCUSDT", "ETHUSDT")] if listed else []
                cadences = {iid: Cadence() for iid in (IID, other)}
                with mock.patch.object(Cadence, "published",
                                       functools.partial(warmup_read.published_settlements, proxy_url=None, get=get)):
                    for iid, cadence in cadences.items():
                        self.assertEqual([], cadence.funding(FundingRateUpdate(
                            iid, Decimal("-0.004"), settlement - 60 * 10**9, settlement - 60 * 10**9, None,
                            settlement)))
                    passed = [cadence.funding(FundingRateUpdate(iid, Decimal("-0.009"), settlement + 781 * 10**9 + n * 300_000_000,
                                                                settlement + 781 * 10**9 + n * 300_000_000, None,
                                                                settlement + 3600 * 10**9))
                              for n, (iid, cadence) in enumerate(cadences.items())]
                history.clear()
                self.assertEqual([[(update.ts_event, update.rate) for update in each] for each in passed],
                                 [[(settlement, Decimal(expected))]] * 2)
                self.assertEqual(len([url for url in urls if "fundingRate" in url]), 1)

class PlanTests(unittest.TestCase):
    def test_instances_keep_membership_from_the_input_start_and_a_non_member_is_refused(self):
        membership = {"BTCUSDT": [[DAY - DAY_NS, DAY + 2 * DAY_NS]], "ETHUSDT": [[DAY - 3 * DAY_NS, DAY - DAY_NS]]}
        with mock.patch("engine.load.episode_membership", side_effect=lambda intervals, _: intervals):
            reads = {"fetch": mock.Mock(), "feeds": mock.Mock(), "entry_terms": mock.Mock()}
            planned = paper.plan(["BTCUSDT"], membership, DAY, DAY, **reads)
            self.assertEqual(list(planned[0].universe_membership), [(DAY, DAY + 2 * DAY_NS)])
            self.assertEqual((planned[0].instrument_id, planned[0].input_start_ns), ("BTCUSDT-PERP.BINANCE", DAY))
            self.assertEqual((planned[0].fetch, planned[0].feeds, planned[0].entry_terms), tuple(reads.values()))
            raised = refused(paper.plan, ["ETHUSDT"], membership, DAY, DAY, **reads, error=Refusal)
        self.assertEqual(raised.code, "PAPER_NOT_IN_UNIVERSE")


class OrderFilled:
    """The attributes of a Nautilus fill the journal reads (a stand-in: the class name is what it records)."""
    instrument_id = IID
    client_order_id = "O-1"
    order_side = "BUY"
    order_type = "STOP_MARKET"
    last_px = Price.from_str("100.5")
    last_qty = Decimal("0.010")
    reduce_only = True
    linked_order_ids = ("O-2", "O-3")
    trigger_price = None
    ts_event = DAY


class EventFieldTests(unittest.TestCase):
    def test_an_event_keeps_its_side_price_quantity_and_ids_as_fields(self):
        found = paper_source._event_fields(OrderFilled())
        self.assertEqual({key: found[key] for key in ("type", "instrument_id", "client_order_id", "order_side",
                                                      "order_type", "last_px", "last_qty", "reduce_only",
                                                      "linked_order_ids", "ts_event")},
                         {"type": "OrderFilled", "instrument_id": str(IID), "client_order_id": "O-1",
                          "order_side": "BUY", "order_type": "STOP_MARKET", "last_px": "100.5", "last_qty": "0.010",
                          "reduce_only": True, "linked_order_ids": ["O-2", "O-3"], "ts_event": DAY})
        self.assertNotIn("trigger_price", found)


class TermsTests(unittest.TestCase):
    MARKET = {"price_increment": "0.10", "size_increment": "0.001", "min_notional": "50"}

    def check(self, *, missing: bool = False, resumed: bool = False, held: tuple = (), **changes):
        """`missing`: the loader gave no instrument for the contract; `held`: a resumed run's open orders on it."""
        loaded = {"price_increment": Price.from_str("0.10"), "size_increment": Quantity.from_str("0.001"),
                  "min_notional": Money(50, Currency.from_str("USDT")), "margin_init": Decimal("0.1"),
                  "margin_maint": Decimal("0.1"), **changes}
        self.market = dict(self.MARKET)
        recorder = paper_recorder.Recorder(paper_recorder.RecorderConfig([str(IID)], {str(IID): self.market}))
        self.addCleanup(paper_journal.STOP.clear)
        self.addCleanup(paper_journal.STOP_REASON.clear)
        cache = SimpleNamespace(instrument=lambda iid: None if missing else SimpleNamespace(**loaded), orders_open=lambda instrument_id: list(held))
        with mock.patch.object(paper_recorder.Recorder, "cache", new_callable=mock.PropertyMock, return_value=cache), \
                mock.patch.object(paper_journal, "SESSION", SimpleNamespace(saved={"cut_ns": 1} if resumed else None)), \
                mock.patch.object(paper_journal, "journal") as journal:
            recorder._check_terms()
        return journal

    def test_the_markets_terms_and_the_loader_rates_pass(self):
        journal = self.check()
        self.assertEqual(paper_journal.STOP_REASON, [])
        journal.assert_not_called()

    def test_another_tick_or_margin_rate_stops_the_run_with_both_values(self):
        for changes, text in (({"price_increment": Price.from_str("0.01")}, "price_increment: market 0.10, exchange 0.01"),
                              ({"margin_init": Decimal("0.05")}, "margin_init: 0.05, leverage set from 0.1")):
            with self.subTest(text=text):
                journal = self.check(**changes)
                self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
                journal.assert_called_once_with("refusal", code="TERMS_CHANGED", instrument_id=str(IID), changed=[text])
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()

    def test_a_resumed_run_goes_on_with_a_finer_tick_and_with_no_other_change(self):
        """#6933: what it holds keeps its stops, and its entries trade on the new terms."""
        finer = {"price_increment": Price.from_str("0.01")}
        for changes, stops in ((finer, False), ({"min_notional": Money(5, Currency.from_str("USDT"))}, True),
                               ({"price_increment": Price.from_str("1.00")}, True), ({"size_increment": Quantity.from_str("0.0001")}, True),
                               ({"min_notional": Money(100, Currency.from_str("USDT"))}, True), ({"min_notional": None}, True),
                               ({**finer, "margin_init": Decimal("0.05")}, True)):
            with self.subTest(changes=changes):
                self.assertEqual(self.check(resumed=True, **changes).called, stops)
                self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"] * stops)
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()

    def test_a_resumed_runs_entries_are_read_against_the_terms_it_loaded(self):
        self.check(resumed=True, price_increment=Price.from_str("0.01"))
        self.assertEqual(self.market, {**self.MARKET, "price_increment": "0.01"})

    def test_an_order_off_the_loaded_tick_stops_a_resume(self):
        """A tick that became finer, then the market's again in a pause: an order on the finer one has no such price.
        Nautilus takes an activation price off the tick at any time."""
        order = SimpleNamespace(client_order_id="O-1", price=None, trigger_price=Price.from_str("99.37"))
        waiting = SimpleNamespace(client_order_id="O-2", trigger_price=Price.from_str("99.30"), activation_price=Price.from_str("99.37"))
        journal = self.check(resumed=True, held=(waiting, order))
        self.assertEqual(journal.call_args.kwargs["changed"], ["price_increment: O-1 at 99.37, exchange 0.10"])
        paper_journal.STOP.clear()
        paper_journal.STOP_REASON.clear()
        self.assertFalse(self.check(resumed=True, held=(order,), price_increment=Price.from_str("0.01")).called)

    def test_a_contract_the_loader_gave_no_instrument_for_stops_the_run(self):
        journal = self.check(missing=True)
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
        journal.assert_called_once_with("refusal", code="TERMS_CHANGED", instrument_id=str(IID),
                                        changed=["the loader gave no instrument"])

    def test_entries_released_behind_a_refused_one_are_not_sent(self):
        """In one release (engine.paper_terms.release) the entries queued behind one refused with TERMS_CHANGED are
        not sent: the run was told to stop."""
        for value in (paper_journal.STOP, paper_journal.STOP_REASON, paper.paper_terms.QUEUE):
            self.addCleanup(value.clear)
        sent = []
        for name, changed in (("O-1", ["price_increment: market 0.10, exchange 0.01"]), ("O-2", []), ("O-3", [])):
            item = paper.paper_terms.Entry(str(IID), SimpleNamespace(client_order_id=name),
                                           send=functools.partial(sent.append, name), end=mock.Mock())
            item.reading.changed = changed
            item.reading.done.set()
            paper.paper_terms.QUEUE.append(item)
        with mock.patch.object(paper_journal, "journal") as journal:
            paper.paper_terms.release(paper_journal.journal, paper_journal.request_stop, stopping=paper_journal.STOP.is_set())
        self.assertEqual(sent, [])
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
        self.assertEqual([(call.args[0], call.kwargs.get("code"), call.kwargs["client_order_id"])
                          for call in journal.call_args_list],
                         [("refusal", "TERMS_CHANGED", "O-1"), ("entry_not_sent", None, "O-2"),
                          ("entry_not_sent", None, "O-3")])


class EntryTermsTests(unittest.TestCase):
    """Binance changes a contract's tick mid-run (C-172): Live refuses the next entry (tests/live_loopback/test_terms.py),
    and Paper reads Binance's terms for each entry the same way, off the node's thread; reduce-only orders go out
    unread."""

    MARKET = {"price_increment": "0.10", "size_increment": "0.001", "min_notional": "50"}

    def setUp(self):
        for value in (paper_journal.STOP, paper_journal.STOP_REASON, paper.paper_terms.QUEUE):
            self.addCleanup(value.clear)
        self.sent = mock.Mock(return_value=None)
        self.journal = mock.Mock()
        # A waiting entry goes out with the time its source submitted it (engine.paper_terms.Waiting._paper_wait).
        held = mock.Mock(side_effect=lambda submitted_ns, *args: self.sent(*args))
        for patcher in (mock.patch.object(order_rules.OrderRules, "submit_order", self.sent),
                        mock.patch.object(order_rules.OrderRules, "_runner_submit_held", held),
                        mock.patch.object(paper.paper_terms, "strategy_ns", lambda _: 0),
                        mock.patch.object(paper_journal, "SESSION", new_paper_session()),
                        mock.patch.object(paper_journal, "journal", self.journal),
                        mock.patch.object(paper_source, "denied_exiting", lambda *_: False),
                        mock.patch.object(paper_source, "violation", lambda *_: None),
                        # An entry given up ends natively (tests.engine.test_paper_market_exit runs that end).
                        mock.patch.object(paper.paper_terms, "native_cache", lambda _: SimpleNamespace(order=lambda _: None)),
                        mock.patch.object(order_rules.OrderRules, "_runner_orders_allowed", return_value=True),
                        mock.patch.object(paper.paper_terms, "CANCELLER", mock.sentinel.canceller),
                        mock.patch("time.sleep")):
            self.enterContext(patcher)
        self.ended = self.enterContext(mock.patch.object(paper.paper_terms.unsent, "cancel"))

    @staticmethod
    def exchange(tick: str, **contract: str | int) -> dict:
        """fapi/v1/exchangeInfo as Binance answers it, the contract's filters and `contract` fields among others."""
        return {"symbols": [
            {"symbol": "ETHUSDT", "filters": []},
            {"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL", "marginAsset": "USDT", **contract,
             "filters": [
                {"filterType": "PRICE_FILTER", "tickSize": tick, "minPrice": "556.80", "maxPrice": "4529764"},
                {"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001", "maxQty": "1000"},
                {"filterType": "MIN_NOTIONAL", "notional": "50"}]}]}

    def source(self):
        source = object.__new__(paper_source._PaperConfigured)
        source._runner_membership = SimpleNamespace(member_at=lambda _: True)
        source._paper_instrument_id = str(IID)
        source._paper_entry_terms = functools.partial(paper.paper_terms.entries, {"BTCUSDT": self.MARKET}, proxy_url=None)
        return source

    @staticmethod
    def tick(*, final: bool = False):
        """The recorder's tick (Recorder.on_stop_timer) once every read started has ended, or at the stop."""
        if not final:
            for item in list(paper.paper_terms.QUEUE):
                item.reading.done.wait(5)
        paper.paper_terms.release(paper_journal.journal, paper_journal.request_stop, stopping=paper_journal.STOP.is_set() or final, final=final)

    def submit(self, answer, *, reduce_only: bool = False, name: str = "O-1"):
        order = SimpleNamespace(is_reduce_only=reduce_only, client_order_id=name, ts_init=7)
        get = mock.Mock(side_effect=answer if isinstance(answer, Exception) else None, return_value=answer)
        with mock.patch.object(klines, "get_json", get):
            paper_source._PaperConfigured.submit_order(self.source(), order)  # type: ignore[arg-type]
            self.tick()
        return order, get

    def test_a_finer_tick_or_a_smaller_minimum_costs_the_entry_alone(self):
        """#6933; the owner, 2027-01-02: as in Live (#6931)."""
        smaller = self.exchange("0.10")
        smaller["symbols"][1]["filters"][2]["notional"] = "5"
        for answer, change in ((self.exchange("0.01"), "price_increment: loaded 0.10, exchange 0.01"),
                               (smaller, "min_notional: loaded 50, exchange 5")):
            with self.subTest(change=change):
                self.journal.reset_mock()
                self.ended.reset_mock()
                order, _ = self.submit(answer)
                self.sent.assert_not_called()
                self.ended.assert_called_once_with(mock.sentinel.canceller, order, paper.paper_terms.ENTRY_GATE)
                self.journal.assert_called_once_with("entry_not_sent", code="TERMS_CHANGED", instrument_id=str(IID), client_order_id="O-1",
                                                     reason=f"Binance changed the contract's terms ({change})")
                self.assertFalse(paper_journal.STOP.is_set())

    def test_a_step_change_a_higher_minimum_or_an_answer_without_one_stops_the_run(self):
        for index, name, value in ((1, "stepSize", "0.0001"), (2, "notional", "100"), (2, "notional", None)):
            with self.subTest(name=name, value=value):
                answer = self.exchange("0.01")
                answer["symbols"][1]["filters"][index][name] = value
                self.submit(answer)
                self.sent.assert_not_called()
                self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
                paper_journal.STOP.clear()
                paper_journal.STOP_REASON.clear()

    def test_an_entry_after_a_coarser_tick_is_not_sent_and_stops_the_run(self):
        _, get = self.submit(self.exchange("1.00"))
        self.sent.assert_not_called()
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
        self.journal.assert_called_once_with("refusal", code="TERMS_CHANGED", instrument_id=str(IID),
                                             client_order_id="O-1",
                                             changed=["price_increment: loaded 0.10, exchange 1.00"])
        self.assertEqual(get.call_args.args, ("https://fapi.binance.com/fapi/v1/exchangeInfo", None))

    def test_an_entry_on_the_markets_terms_is_sent(self):
        order, _ = self.submit(self.exchange("0.10"))
        self.sent.assert_called_once()
        self.assertIs(self.sent.call_args.args[0], order)
        self.journal.assert_not_called()
        self.assertEqual(paper_journal.STOP_REASON, [])

    def test_a_reduce_only_order_is_sent_without_a_read(self):
        order, get = self.submit(self.exchange("0.01"), reduce_only=True)
        get.assert_not_called()
        self.assertIs(self.sent.call_args.args[0], order)
        self.assertEqual(paper_journal.STOP_REASON, [])

    def test_an_entry_on_a_contract_binance_does_not_trade_is_not_sent_and_the_run_goes_on(self):
        """#3674: as Live admits an entry (engine.live_venue.require_admission), only on a TRADING USDT-margined
        perpetual; a SETTLING one keeps sending bars. Reduce-only orders go out unread."""
        for field, value in (("status", "SETTLING"), ("status", "PENDING_TRADING"),
                             ("contractType", "CURRENT_QUARTER"), ("marginAsset", "USDC")):
            with self.subTest(field=field, value=value):
                self.sent.reset_mock()
                self.journal.reset_mock()
                self.submit(self.exchange("0.10", **{field: value}))
                self.sent.assert_not_called()
                self.assertEqual(paper_journal.STOP_REASON, [])
                [call] = self.journal.call_args_list
                self.assertEqual(call.args, ("entry_not_sent",))
                self.assertEqual((call.kwargs["code"], call.kwargs["client_order_id"]), ("PAPER_INSTRUMENT", "O-1"))
                self.assertIn(f"{field} {value}", call.kwargs["reason"])
        self.journal.reset_mock()  # a scheduled delisting: out of the pool, as in a replay from the notice on
        self.submit(self.exchange("0.10", deliveryDate=1))
        self.sent.assert_not_called()
        self.journal.assert_called_once_with("entry_not_sent", code="PAPER_NOT_A_MEMBER", reason=paper.paper_terms.SCHEDULED,
                                             ts_ns=7, instrument_id=str(IID), client_order_id="O-1")
        # The entry's own read began before the notice and ended after the runner's read showed it.
        self.journal.reset_mock()
        left = SimpleNamespace(_runner_membership=SimpleNamespace(scheduled=True))
        with mock.patch.dict(paper_source.strategy_runtime.STRATEGIES, {str(IID): left}):
            for answer in (self.exchange("0.10"), OSError("connection reset")):
                self.submit(answer)
        self.sent.assert_not_called()
        self.assertEqual([call.kwargs["code"] for call in self.journal.call_args_list], ["PAPER_NOT_A_MEMBER"] * 2)
        order, get = self.submit(self.exchange("0.10", status="SETTLING"), reduce_only=True)
        get.assert_not_called()
        self.assertIs(self.sent.call_args.args[0], order)

    def test_only_a_delisted_contract_s_position_goes_without_the_protection_check(self):
        session, position = paper_journal.SESSION, SimpleNamespace(instrument_id=IID, id="P-1")
        recorder = SimpleNamespace(cache=SimpleNamespace(positions_open=lambda: [position]), clock=mock.Mock(), _cancel=mock.Mock(),
                                   cadence={}, gaps=mock.Mock(**{"update.side_effect": lambda now, filled: [*filled], "since": {"P-1": 1}}))
        session.ended = session.paused = frozenset({str(IID)})
        with mock.patch.multiple(paper_recorder, signed=lambda _: Decimal(1)), \
                mock.patch.multiple(protection, of_position=mock.Mock(), stop_quantity=lambda *_: Decimal(0), filling=mock.Mock()):
            paper_recorder.Recorder._protection(recorder)
            self.assertEqual([call.args[0] for call in self.journal.call_args_list], ["protection_gap"], "paused: still held")
            paper_recorder.Recorder._delisted(recorder, {str(IID): 5})
            self.assertEqual((session.ended, session.paused), ({str(IID)}, frozenset()))
            paper_recorder.Recorder._protection(recorder)
        self.assertEqual([call.args[0] for call in self.journal.call_args_list], ["protection_gap", "delisted"])

    def test_no_order_of_a_source_goes_out_on_a_contract_binance_delisted(self):
        """#6390: a replay's engine takes none after a settlement either; the Sandbox would fill it at the last price."""
        for paused, said in ((frozenset(), "Binance delisted"), (frozenset({str(IID)}), "Binance had paused")):
            for reduce_only in (False, True):
                with self.subTest(reduce_only=reduce_only, paused=paused), \
                        mock.patch.object(paper_journal.SESSION, "ended", frozenset({str(IID)})), \
                        mock.patch.object(paper_journal.SESSION, "paused", paused):
                    self.journal.reset_mock()
                    _, get = self.submit(self.exchange("0.10"), reduce_only=reduce_only)
                    get.assert_not_called()
                    self.sent.assert_not_called()
                    [call] = self.journal.call_args_list
                    self.assertEqual((call.args, call.kwargs["code"], call.kwargs["client_order_id"]),
                                     (("entry_not_sent",), "PAPER_INSTRUMENT", "O-1"))
                    self.assertTrue(call.kwargs["reason"].startswith(said))
        self.assertEqual(paper_journal.STOP_REASON, [])

    def test_a_contract_answer_without_its_status_refuses_the_entry(self):
        answer = self.exchange("0.10")
        del answer["symbols"][1]["status"]
        self.submit(answer)
        self.sent.assert_not_called()
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])

    def test_an_answer_without_the_contract_refuses_the_entry(self):
        self.submit({"symbols": [{"symbol": "ETHUSDT", "filters": []}]})
        self.sent.assert_not_called()
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])

    def test_a_failed_read_ends_only_its_entry_and_the_run_goes_on(self):
        """#6748: a ban of some seconds says nothing of the contract's terms."""
        def banned(status: int) -> urllib.error.HTTPError:
            headers = email.message.Message()
            headers["Retry-After"] = "10"
            return urllib.error.HTTPError("https://fapi.binance.com/fapi/v1/exchangeInfo", status, "banned", headers, io.BytesIO())
        for failure in (OSError("connection reset"), banned(429), banned(418), {"code": -1003}):
            if isinstance(failure, urllib.error.HTTPError):
                self.addCleanup(failure.close)
            with self.subTest(failure=failure):
                self.journal.reset_mock()
                self.ended.reset_mock()
                self.sent.reset_mock()
                order, _ = self.submit(failure)
                self.sent.assert_not_called()
                self.ended.assert_called_once_with(mock.sentinel.canceller, order, paper.paper_terms.ENTRY_GATE)
                self.assertFalse(paper_journal.STOP.is_set())
                [call] = self.journal.call_args_list
                self.assertEqual((call.args, call.kwargs["code"], call.kwargs["client_order_id"]),
                                 (("entry_not_sent",), "PAPER_TERMS_UNREAD", "O-1"))
                self.assertIn("were not read", call.kwargs["reason"])
                later, _ = self.submit(self.exchange("0.10"), name="O-2")
                self.assertEqual([sent.args[0] for sent in self.sent.call_args_list], [later])

    def test_a_failed_read_at_the_stop_ends_no_entry(self):
        """Its source could answer the cancel with another entry while the last ones are released."""
        paper_journal.STOP.set()
        self.submit(OSError("connection reset"))
        self.ended.assert_not_called()
        self.journal.assert_called_once_with("entry_not_sent", reason="the run is stopping", instrument_id=str(IID),
                                             client_order_id="O-1")

    def test_an_entry_waits_for_the_starts_first_data_and_is_not_sent_once_that_is_late(self):
        """#7040. An exit does not wait, nor an entry of a run that stops."""
        queue, order = paper.paper_terms.QUEUE, SimpleNamespace(client_order_id="E-1", is_reduce_only=False, ts_init=0)
        release = functools.partial(paper.paper_terms.release, self.journal, mock.Mock())

        def waiting():
            queue.clear()
            paper.paper_terms.queue(lambda iids: [(None, [])] * len(iids), str(IID), order, send := mock.Mock(), end := mock.Mock())
            queue[0].reading.done.wait(5)
            return send, end
        send, end = waiting()
        release(stopping=False, waits=True)
        self.assertEqual((send.call_count, end.call_count, len(queue)), (0, 0, 1))
        release(stopping=False)
        send.assert_called_once()
        send, end = waiting()
        release(stopping=False, unheard="no first data since the start: X")
        end.assert_called_once_with(False)
        send.assert_not_called()
        self.journal.assert_called_with("entry_not_sent", code="PAPER_FIRST_DATA_MISSING", reason="no first data since the start: X",
                                        instrument_id=str(IID), client_order_id="E-1")
        send, end = waiting()
        release(stopping=True, waits=True)
        self.assertEqual((send.call_count, queue), (0, []))

    def test_a_slow_read_holds_only_its_entry_and_later_ones_not_the_node(self):
        """While Binance is slow to answer, the entry waits unsent and the node goes on: its submit returns at once, a
        reduce-only order is sent, the recorder's tick sends nothing, no checkpoint is cut; the entries go out in order
        once the read ends."""
        answered = threading.Event()

        def slow(url, proxy_url, timeout=10):
            answered.wait(10)
            return self.exchange("0.10")
        with mock.patch.object(klines, "get_json", slow):
            began = time.monotonic()
            source = self.source()
            first, second, stop = (SimpleNamespace(is_reduce_only=reduce_only, client_order_id=name)
                                   for name, reduce_only in (("O-1", False), ("O-2", False), ("O-3", True)))
            for order in (first, second, stop):
                paper_source._PaperConfigured.submit_order(source, order)  # type: ignore[arg-type]
            self.assertLess(time.monotonic() - began, 1)
            self.assertEqual([call.args[0] for call in self.sent.call_args_list], [stop])
            paper.paper_terms.release(paper_journal.journal, paper_journal.request_stop, stopping=False)
            self.assertEqual(len(paper.paper_terms.QUEUE), 2)
            session = paper_session.Session.__new__(paper_session.Session)
            session.pause_error, session.depth, session.stopped_ns, session.supported, session.ready = (
                None, 0, None, True, True)
            with self.assertRaisesRegex(Exception, "an entry waits for its terms read"):
                session.cut(SimpleNamespace(orders=list))
            answered.set()
            self.tick()
        self.assertEqual([call.args[0] for call in self.sent.call_args_list], [stop, first, second])
        self.assertEqual(paper.paper_terms.QUEUE, [])

    def test_a_bars_entries_share_one_reader_and_its_reads(self):
        """#4266: entries a bar submits together wait on one reader thread, and the entries queued while a read runs
        share the next one: two exchangeInfo answers for fifty entries, not fifty threads and fifty answers."""
        answered, readers = threading.Event(), set()

        def slow(url, proxy_url, timeout=10):
            readers.add(threading.get_ident())
            answered.wait(10)
            return self.exchange("0.10")
        orders = [SimpleNamespace(is_reduce_only=False, client_order_id=f"O-{n}") for n in range(50)]
        with mock.patch.object(klines, "get_json", mock.Mock(side_effect=slow)) as get:
            source = self.source()
            for order in orders:
                paper_source._PaperConfigured.submit_order(source, order)  # type: ignore[arg-type]
            answered.set()
            self.tick()
        self.assertLessEqual(get.call_count, 2)
        self.assertEqual(len(readers), 1)
        self.assertEqual([call.args[0] for call in self.sent.call_args_list], orders)

    def test_an_entry_still_waiting_at_the_stop_is_not_sent(self):
        answered = threading.Event()
        with mock.patch.object(klines, "get_json", lambda *_, **__: answered.wait(10) and self.exchange("0.10")):
            paper_source._PaperConfigured.submit_order(self.source(), SimpleNamespace(is_reduce_only=False,  # type: ignore[arg-type]
                                                                               client_order_id="O-1"))
            [item] = paper.paper_terms.QUEUE
            self.tick(final=True)
            answered.set()
            item.reading.done.wait(5)  # the read ends within the patch: no test reaches Binance
        self.sent.assert_not_called()
        self.journal.assert_called_once_with("entry_not_sent", reason="the run is stopping", instrument_id=str(IID),
                                             client_order_id="O-1")

    def test_a_pause_ends_each_waiting_entry_for_its_source_but_none_submitted_in_answer(self):
        """#6839: the source's state is saved for the resume, after which no order could end the entry it waits for."""
        for value in (paper_journal.STOP, paper_journal.STOP_REASON, paper.paper_terms.QUEUE):
            self.addCleanup(value.clear)
        source, release = self.source(), functools.partial(paper.paper_terms.release, paper_journal.journal, paper_journal.request_stop, pausing=True)
        orders = [SimpleNamespace(is_reduce_only=False, client_order_id=f"O-{n}", ts_init=7) for n in range(5)]
        answers = iter(orders[2:4])
        self.ended.side_effect = lambda *_: [paper_source._PaperConfigured.submit_order(source, order) for order in [next(answers, None)] if order]
        with mock.patch.object(klines, "get_json", return_value=self.exchange("0.10")):
            for waiting in (orders[:2], orders[2:4], orders[4:]):  # two at the pause, one each answers with, one of a later bar
                if waiting != orders[2:4]:
                    for order in waiting:
                        paper_source._PaperConfigured.submit_order(source, order)  # type: ignore[arg-type]
                    for item in paper.paper_terms.QUEUE:
                        item.reading.done.wait(5)
                self.assertTrue(all(item.reading.done.is_set() for item in paper.paper_terms.QUEUE))  # the pause waits for no answer's read
                release(stopping=True)
        self.assertEqual([call.args[1] for call in self.ended.call_args_list], [*orders[:2], orders[4]])
        self.assertEqual([call.kwargs["client_order_id"] for call in self.journal.call_args_list], [f"O-{n}" for n in range(5)])
        self.assertEqual((paper.paper_terms.QUEUE, self.sent.call_args_list), ([], []))

    def test_a_cancelled_waiting_entry_is_never_sent_and_is_ended_natively(self):
        for sent_on, both, command in ((0, False, lambda source, name: source.cancel_order(name)),
                                       (0, False, lambda source, name: source.cancel_orders(iter([name]))),
                                       (1, False, lambda source, name: source.cancel_all_orders(IID, OrderSide.BUY)),
                                       (1, True, lambda source, name: source.cancel_all_orders(IID, OrderSide.NO_ORDER_SIDE))):
            answered = threading.Event()
            source, order, other = self.source(), *(SimpleNamespace(
                is_reduce_only=False, client_order_id=name, side=side) for name, side in
                (("O-1", OrderSide.BUY), ("O-2", OrderSide.SELL)))
            native = mock.Mock(return_value=None)
            with self.subTest(command=command), \
                    mock.patch.object(klines, "get_json", lambda *_, **__: answered.wait(10) and self.exchange("0.10")), \
                    mock.patch.object(order_rules.OrderRules, "cancel_order", native), \
                    mock.patch.object(order_rules.OrderRules, "cancel_orders", native), \
                    mock.patch.object(order_rules.OrderRules, "cancel_all_orders", native), \
                    mock.patch.object(order_rules.OrderRules, "_runner_orders_allowed", return_value=True), \
                    mock.patch.object(paper.paper_terms, "native_cache", lambda _: SimpleNamespace(order=lambda _: None)), \
                    mock.patch.object(paper.paper_terms, "CANCELLER", mock.sentinel.canceller), \
                    mock.patch.object(paper.paper_terms.unsent, "cancel") as ended:
                self.sent.reset_mock()
                paper_source._PaperConfigured.submit_order(source, other)  # type: ignore[arg-type]
                paper_source._PaperConfigured.submit_order(source, order)  # type: ignore[arg-type]
                command(source, "O-1")
                ended.assert_not_called()  # after the source's callback, not within it
                self.assertEqual(native.call_count, sent_on)  # a cancel of all also cancels the sent orders
                answered.set()
                self.tick()
                self.assertEqual(ended.call_args_list[-1], mock.call(paper.paper_terms.CANCELLER, order, paper.paper_terms.ENTRY_GATE))
                self.assertEqual(ended.call_count, 2 if both else 1)
            self.assertEqual([call.args[0] for call in self.sent.call_args_list], [] if both else [other])
            self.assertEqual(paper.paper_terms.QUEUE, [])
        self.journal.assert_not_called()

    def cancelled(self, answer, known=None, refused=None):
        order, native = SimpleNamespace(is_reduce_only=False, client_order_id="O-1"), mock.Mock(return_value=None)
        source = self.source()
        with mock.patch.object(klines, "get_json", return_value=answer), \
                mock.patch.object(order_rules.OrderRules, "cancel_order", native), \
                mock.patch.object(order_rules.OrderRules, "_runner_orders_allowed", return_value=True), \
                mock.patch.object(paper.paper_terms, "native_cache", lambda _: SimpleNamespace(order=lambda _: known)), \
                mock.patch.object(paper.paper_terms, "CANCELLER", mock.sentinel.canceller), \
                mock.patch.object(paper.paper_terms.unsent, "cancel") as ended:
            paper_source._PaperConfigured.submit_order(source, order)  # type: ignore[arg-type]
            source.cancel_order("O-1")  # type: ignore[arg-type]
            with mock.patch.object(paper_journal, "SESSION", SimpleNamespace(command=lambda _: refused)):
                self.tick()
        self.sent.assert_not_called()
        return ended, native

    def test_a_cancelled_entrys_terms_still_refuse_and_stop_the_run(self):
        ended, _ = self.cancelled(self.exchange("1.00"))
        ended.assert_called_once()
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])

    def test_a_cancelled_resubmission_cancels_the_order_the_native_cache_holds(self):
        ended, native = self.cancelled(self.exchange("0.10"), known=object())
        ended.assert_not_called()
        native.assert_called_once_with("O-1", None, None)

    def test_a_cancel_made_before_a_refused_recovery_still_ends_the_order_the_native_cache_holds(self):
        ended, native = self.cancelled(self.exchange("0.10"), known=object(), refused="refused")
        ended.assert_not_called()
        native.assert_called_once_with("O-1", None, None)

    def test_a_cancel_with_parameters_reaches_the_order_rules(self):
        answered = threading.Event()
        order, native = SimpleNamespace(is_reduce_only=False, client_order_id="O-1"), mock.Mock(return_value=None)
        with mock.patch.object(klines, "get_json", lambda *_, **__: answered.wait(10) and self.exchange("0.10")), \
                mock.patch.object(order_rules.OrderRules, "cancel_order", native):
            source = self.source()
            paper_source._PaperConfigured.submit_order(source, order)  # type: ignore[arg-type]
            source.cancel_order("O-1", None, {"a": 1})  # type: ignore[arg-type]
            answered.set()
            self.tick()
        native.assert_called_once()
        self.sent.assert_called_once()


class SandboxConfigTests(unittest.TestCase):
    def test_the_sandbox_leaves_position_ids_to_the_execution_engine(self):
        """A recovery restarts the matching engine's own position counter and contract order, so a resting
        limit entry's ID from it would collide with a cached position (20261114-33); the execution engine's
        IDs live in the cache."""
        builder = mock.MagicMock()
        with mock.patch.object(realtime.LiveNodeBuilder, "from_config", return_value=builder), mock.patch.object(paper, "Recorder"), \
                mock.patch.object(paper.history, "ACTORS", []):  # the warm-up actor registers itself here
            paper.build_node([], SimpleNamespace(warmup=()), None, (Decimal("0.0002"), Decimal("0.0005")),
                             Path("/nonexistent"), "3", {}, new_paper_session())
        configs = [call.args[2] for call in builder.mock_calls if call[0].endswith("add_simulated_exec_client")]
        self.assertEqual(len(configs), 1)
        self.assertFalse(configs[0].use_position_ids)

    def test_a_recorder_the_node_did_not_register_is_refused(self):
        with mock.patch.object(realtime.LiveNodeBuilder, "from_config", return_value=mock.MagicMock()), \
                mock.patch.object(paper.history, "ACTORS", []):
            caught = refused(paper.build_node, [], SimpleNamespace(warmup=()), None,
                             (Decimal("0.0002"), Decimal("0.0005")), Path("/nonexistent"), "3", {}, new_paper_session(), error=Refusal)
        self.assertEqual(caught.code, "NATIVE_EXECUTION_FAILED")


    def test_a_checkpoint_without_source_state_restores_only_a_source_without_the_protocol_as_held(self):
        """`sources` empty is a held checkpoint exactly when the source is not Session.supported; a held start adds a
        holder per contract, never the source."""
        account = SimpleNamespace(id="SANDBOX-001", balance_total=lambda _: paper.Money(Decimal(1000),
                                                                                       paper.Currency.from_str("USDT")))
        planned = [paper_source.PaperInputs(str(IID), DAY, "R1-BTCUSDT", None, DAY, None, None, None)]  # type: ignore[arg-type]
        self.addCleanup(paper.strategy_runtime.STRATEGIES.clear)
        # A source with the protocol whose checkpoint has the account and no state was held by an earlier recovery:
        # the Session holds it again before the node is built, so a node asked to restore it is refused.
        for supported, sources, refuses in ((False, {}, False), (True, {}, True), (False, {"BTC": {}}, True),
                                            (True, {"BTC": {}}, False)):
            with self.subTest(supported=supported, sources=sources):
                session = paper.Session.__new__(paper.Session)
                session.saved, session.working, session.declared = {"sources": sources}, set(), supported
                session.supported, session.fallen, session.settled = supported, None, frozenset()
                session.backend = SimpleNamespace(config=None, port=1, accounts=lambda: {"a": account},
                                                  open_contracts=lambda: set())
                builder = mock.MagicMock()
                with mock.patch.object(realtime.LiveNodeBuilder, "from_config", return_value=builder), \
                        mock.patch.object(paper, "Recorder"), mock.patch.object(paper.history, "ACTORS", []), \
                        mock.patch.object(paper.strategy_runtime, "configure_strategy") as configure:
                    if refuses:
                        with self.assertRaises(paper.checkpoint.Refusal):
                            paper.build_node(planned, SimpleNamespace(warmup=()), None,
                                             (Decimal("0.0002"), Decimal("0.0005")), Path("/nonexistent"), "3", {},
                                             session)
                        continue
                    node, _ = paper.build_node(planned, SimpleNamespace(warmup=()), None,
                                            (Decimal("0.0002"), Decimal("0.0005")), Path("/nonexistent"), "3", {},
                                            session)
                added = node.add_strategy.call_args.args[0]
                self.assertEqual(isinstance(added, paper_source.Holder), not (supported and sources))
                self.assertEqual(configure.called, bool(supported and sources))

    def test_the_sandbox_takes_the_contracts_matching_terms_a_replay_venue_takes(self):
        """liquidity_consumption and queue_position come from the account contract, as in engine.run.add_venue, so
        changing the contract changes Paper's Sandbox too (20261114-39); the contract's current values are the native
        defaults, which a paired in-process replay confirmed give identical orders, fills, positions and account."""
        def configured() -> SimpleNamespace:
            builder = mock.MagicMock()
            with mock.patch.object(realtime.LiveNodeBuilder, "from_config", return_value=builder), \
                    mock.patch.object(paper, "Recorder"), mock.patch.object(paper.history, "ACTORS", []):
                paper.build_node([], SimpleNamespace(warmup=()), None, (Decimal("0.0002"), Decimal("0.0005")),
                                 Path("/nonexistent"), "3", {}, new_paper_session())
            return [call.args[2] for call in builder.mock_calls if call[0].endswith("add_simulated_exec_client")][0]

        config = configured()
        self.assertEqual((config.liquidity_consumption, config.queue_position),
                         (paper.ACCOUNT_CONTRACT["liquidity_consumption"], paper.ACCOUNT_CONTRACT["queue_position"]))
        with mock.patch.dict(paper.ACCOUNT_CONTRACT, {"liquidity_consumption": True, "queue_position": True}):
            changed = configured()
        self.assertEqual((changed.liquidity_consumption, changed.queue_position), (True, True))


class NativeReportTests(unittest.TestCase):
    """The run's reports (engine.paper.write_native_reports) are the same for a run that was paused and resumed as for
    one that was not: rc7 changes the cache a resume restores in ways no trading made."""

    def state(self, total: str, locked: str = "0", margins: tuple = (), ts: int = DAY):
        from nautilus_trader.core import UUID4
        from nautilus_trader.model import (AccountBalance, AccountId, AccountState, AccountType, Currency,
                                           MarginBalance, Money)
        usdt = Currency.from_str("USDT")
        return AccountState(AccountId("BINANCE-SANDBOX-001"), AccountType.MARGIN,
                            [AccountBalance(Money(Decimal(total), usdt), Money(Decimal(locked), usdt),
                                            Money(Decimal(total) - Decimal(locked), usdt))],
                            [MarginBalance(Money(Decimal(initial), usdt), Money(Decimal(maintenance), usdt), IID)
                             for initial, maintenance in margins],
                            False, UUID4(), ts, ts, usdt)

    def write(self, states: list, resumed: tuple = (), orders: list | None = None) -> tuple:
        import pandas as pd
        from nautilus_trader.model import MarginAccount
        account = MarginAccount(states[0], True)
        for state in states[1:]:
            account.apply(state)
        cache = SimpleNamespace(orders=list, positions=list, position_snapshots=list,
                                account_for_venue=lambda venue: account,
                                order=lambda order_id: SimpleNamespace(time_in_force="GTC", expire_time=None))
        output = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (output / "events.jsonl").write_text("".join(
            f'{{"execution": "bars", "kind": "resumed", "wall_ns": {at}}}\n' for at in resumed), encoding="utf-8")
        native = pd.DataFrame(orders or [], columns=["client_order_id", "status", "filled_qty", "liquidity_side"])
        with mock.patch("nautilus_trader.analysis.ReportProvider.generate_orders_report",
                        return_value=native.set_index("client_order_id")):
            paper.write_native_reports(output, cache, PaperAccount(output, SimpleNamespace(restored=None)))
        return (pd.read_csv(output / paper.REPORTS / "account.csv", dtype=str),
                pd.read_csv(output / paper.REPORTS / "orders.csv", dtype=str, keep_default_na=False))

    def test_an_order_without_a_fill_has_no_liquidity_side_and_a_filled_one_keeps_its_own(self):
        """rc7's matching engine marks every order it restores MAKER (restore_open_order) and a resting limit order
        it accepts, but not a stop it accepts: a stop canceled unfilled read MAKER only after a resume."""
        _, orders = self.write([self.state("100000")], orders=[
            ("O-1", "CANCELED", "0.000", "MAKER"), ("O-2", "CANCELED", "0.000", "NO_LIQUIDITY_SIDE"),
            ("O-3", "FILLED", "0.010", "TAKER"), ("O-4", "FILLED", "0.010", "MAKER")])
        self.assertEqual(dict(zip(orders["client_order_id"], orders["liquidity_side"], strict=True)),
                         {"O-1": "NO_LIQUIDITY_SIDE", "O-2": "NO_LIQUIDITY_SIDE", "O-3": "TAKER", "O-4": "MAKER"})

    def test_a_resumed_accounts_repeated_states_and_the_sandboxs_restatement_are_left_out(self):
        """rc7's Redis cache appends the account's last state on every cache update, so the restored account repeats
        states under one event ID; the Sandbox restates the balance with no margin when it connects again."""
        start = self.state("100000")
        opened = self.state("100000", "333", ((333, 0),), ts=DAY + MINUTE_NS)
        paused = DAY + 5 * MINUTE_NS
        restated = self.state("100000", ts=paused + 10**9)
        closed = self.state("99998.5", ts=paused + 3 * MINUTE_NS)
        account, _ = self.write([start, start, opened, opened, opened, restated, closed], resumed=(paused,))
        self.assertEqual(list(zip(account["total"], account["locked"], strict=True)),
                         [("100000.00000000", "0.00000000"), ("100000.00000000", "333.00000000"),
                          ("99998.50000000", "0.00000000")])

    def test_a_report_written_as_the_run_goes_across_purges_and_a_resume_is_the_whole_runs(self):
        """#5271: the account report is written as the run goes while states older than a day leave the cache, and a
        recovery continues it from its checkpoint: its bytes are those of the report of every state at once."""
        from nautilus_trader.analysis import ReportProvider
        from nautilus_trader.model import MarginAccount
        from engine.paper_account import account_states
        hour = 60 * MINUTE_NS
        states = [self.state(str(100000 - n), str(n % 3 * 100), ((n % 3 * 100, 0),) if n % 3 else (),
                             ts=DAY + n * 5 * hour) for n in range(12)]
        paused = DAY + 31 * hour
        restated = self.state(str(100000 - 6), ts=paused + 10**9)  # the Sandbox's, of the state before the pause
        output = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (output / "events.jsonl").write_bytes(b"")

        def cache(account):
            return SimpleNamespace(account_for_venue=lambda venue: account)

        first = MarginAccount(states[0], True)
        report = PaperAccount(output, SimpleNamespace(restored=None))
        report.write(cache(first))
        for n in range(1, 7):
            first.apply(states[n])
            report.write(cache(first))
            if n == 6:
                first.purge_account_events(states[n].ts_event, 86_400)
        self.assertEqual(len(first.events), 5)  # the last day's: states 0 and 1 are older
        # The native cache restores the account at the cut with its states repeated (rc7 appends one per update).
        second = MarginAccount(first.events[0], True)
        for event in [event for event in first.events for _ in (0, 1)][1:]:
            second.apply(event)
        (output / "events.jsonl").write_text(f'{{"kind": "resumed", "wall_ns": {paused}}}\n', encoding="utf-8")
        resumed = PaperAccount(output, SimpleNamespace(restored={"account_bytes": 0},
                                                       accounts=lambda: {"BINANCE-SANDBOX-001": second}))
        second.apply(restated)
        for n in range(7, 12):
            second.apply(states[n])
            resumed.write(cache(second))
            if n == 9:
                second.purge_account_events(states[n].ts_event, 86_400)
        resumed.spool.to_csv(output / "streamed.csv", index=True, index_label="ts_event")
        every = [*[state for state in states[:7] for _ in (0, 1)], restated, *states[7:]]
        ReportProvider.generate_account_report(SimpleNamespace(events=account_states(every, [paused]))).to_csv(
            output / "whole.csv", index=True, index_label="ts_event")
        self.assertEqual((output / "streamed.csv").read_bytes(), (output / "whole.csv").read_bytes())
        self.assertEqual((output / "streamed.csv").read_bytes().count(b"\n"), 13)  # 12 states, the restatement out

    def test_a_purge_writes_first_and_trims_the_native_list_to_the_first_state_the_cache_kept(self):
        """rc7's cache hands out a copy of the account: the trim reads the purged one, not the copy from before; a
        failed trim leaves the report going."""
        from nautilus_trader.model import MarginAccount
        hour = 60 * MINUTE_NS
        states = [self.state(str(100000 - n), ts=DAY + n * 10 * hour) for n in range(4)]
        held = MarginAccount(states[0], True)
        for state in states[1:]:
            held.apply(state)
        native = SimpleNamespace(account=held)

        def purge(ts_now, lookback_secs):  # the cache's account is then another object, as rc7's copies are
            kept = [event for event in held.events if event.ts_event + lookback_secs * 10**9 > ts_now]
            native.account = MarginAccount(kept[0], True)
            for event in kept[1:]:
                native.account.apply(event)

        cache = SimpleNamespace(account_for_venue=lambda venue: native.account, purge_account_events=purge)
        output = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (output / "events.jsonl").write_bytes(b"")
        backend = SimpleNamespace(restored=None, trim=mock.Mock())
        report = PaperAccount(output, backend)
        report.purged = -10**9  # due
        with mock.patch("time.time_ns", return_value=DAY + 40 * hour):
            report.tick(cache)
        self.assertIsNone(report.failed)
        backend.trim.assert_called_once_with("BINANCE-SANDBOX-001", str(states[2].event_id))
        self.assertEqual((output / "account.spool").read_bytes().count(b"\n"), 5)  # all four written before
        # The native cache may stall a while (NativeCache.health): a failed trim stays pending, the report goes on.
        backend.trim.side_effect = OSError("the native cache did not answer")
        report.purged = -10**9
        with mock.patch("time.time_ns", return_value=DAY + 41 * hour):
            report.tick(cache)
        native.account.apply(self.state("99990", ts=DAY + 42 * hour))
        report.tick(cache)
        self.assertIsNone(report.failed)
        self.assertEqual((output / "account.spool").read_bytes().count(b"\n"), 6)

    def test_a_state_that_restates_nothing_stays_and_a_run_never_resumed_keeps_its_first(self):
        start = self.state("100000")
        opened = self.state("100000", "333", ((333, 0),), ts=DAY + MINUTE_NS)
        paused = DAY + 5 * MINUTE_NS
        for name, first in (("margins", self.state("100000", "333", ((333, 0),), ts=paused + 10**9)),
                            ("balance", self.state("99999", ts=paused + 10**9))):
            with self.subTest(name):
                account, _ = self.write([start, opened, first], resumed=(paused,))
                self.assertEqual(len(account), 3)
        account, _ = self.write([start, opened])
        self.assertEqual(list(account["locked"]), ["0.00000000", "333.00000000"])
