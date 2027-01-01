"""Paper's and Live's order at a minute's close is the replay's (engine.boundary)."""
import concurrent.futures
import io
import queue
import unittest
from types import SimpleNamespace
from unittest import mock

from nautilus_trader.adapters.binance import BinanceBar
from nautilus_trader.model import BarType, CustomData, StrategyId
from nautilus_trader.trading import Strategy

from engine import boundary, flow, strategy as strategy_runtime, warmup_venue
from tests.engine.helpers import subscribe
from tests.engine.test_fill_model import BAR_TYPE, INSTRUMENT_ID, closes, minute as native_minute, native_engine

MINUTE, HOUR = 60_000_000_000, 3_600_000_000_000
AAA, BBB = "AAAUSDT-PERP.BINANCE", "BBBUSDT-PERP.BINANCE"
CLOSE = 10 * HOUR  # a close of the minute, the hour and the four hours


def kline(period: str, close: int, iid: str = AAA):
    return SimpleNamespace(bar_type=BarType.from_str(f"{iid}-{period}-LAST-EXTERNAL"), ts_event=close - 1_000_000)


def follows(value):
    """What Binance's client sends right after the kline `value`."""
    prices = dict.fromkeys(("open", "high", "low", "close"), "1.00")
    return CustomData(flow.data_type(value.bar_type), BinanceBar.from_dict({
        "type": "BinanceBar", "bar_type": str(value.bar_type), **prices, "volume": "2.000", "quote_volume": "2.0",
        "count": 1, "taker_buy_base_volume": "1.000", "taker_buy_quote_volume": "1.0", "ts_event": value.ts_event,
        "ts_init": value.ts_event}))


class Source:
    def __init__(self, *kinds: str, since: int = CLOSE - 1):
        """Subscribed at `since`: by default each type's first close after it is CLOSE."""
        self.seen: list[str] = []
        for kind in ("AAA 1-MINUTE", *kinds):
            iid, period = kind.split()
            subscribe(self, f"{iid}USDT-PERP.BINANCE-{period}-LAST-EXTERNAL", since)

    def deliver(self, source, value):
        self.seen.append(str(value.bar_type)[:3] + " " + str(value.bar_type).split("BINANCE-")[1].removesuffix(
            "-LAST-EXTERNAL"))

    def bar(self, value):
        boundary.bar(self, value, self.deliver)

    def flow(self, value):
        """The kline's trades and taker buys, as they come from the client."""
        def deliver(_, data):
            self.seen.append(str(data.data.bar_type).split("BINANCE-")[1].removesuffix("-LAST-EXTERNAL") + " flow")
        boundary.flow_row(self, follows(value), deliver)

    def follow(self, *periods: str):
        strategy_runtime.klines_of(self)["flows"].update(f"{AAA}-{period}-LAST-EXTERNAL" for period in periods)
        return self

    def funding(self, at: int):
        boundary.event(self, at, lambda: self.seen.append("funding"))

    def timer(self, at: int):
        boundary.timer(self, lambda event: self.seen.append("timer"))(SimpleNamespace(ts_event=at))


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.alerts: dict = {}
        self.now = CLOSE
        clock = SimpleNamespace(timestamp_ns=lambda: self.now, set_time_alert_ns=lambda name, at, callback: self.alerts.setdefault(at, callback),
                                cancel_timer=lambda name: self.alerts.pop(int(name.removeprefix("boundary-"))))
        for patch in (mock.patch.dict(strategy_runtime.STRATEGIES, {AAA: object(), BBB: object()}, clear=True),
                      mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock))):
            patch.start()
            self.addCleanup(patch.stop)

    def fire(self, at: int):
        self.alerts.pop(at)(SimpleNamespace(ts_event=at, ts_init=at))

    def test_a_close_goes_by_contract_then_the_shorter_period_whatever_order_binance_sends(self):
        source = Source("AAA 1-HOUR", "AAA 4-HOUR", "BBB 1-MINUTE")
        for name in ("BBB 1-MINUTE", "AAA 4-HOUR", "AAA 1-MINUTE"):  # the replay: AAA's minute, hour, 4 h, BBB's
            iid, period = name.split()
            source.bar(kline(period, CLOSE, f"{iid}USDT-PERP.BINANCE"))
        self.assertEqual(source.seen, [])
        self.assertTrue(boundary.pending(source))
        source.bar(kline("1-HOUR", CLOSE))
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "AAA 1-HOUR", "AAA 4-HOUR", "BBB 1-MINUTE"])
        self.assertFalse(boundary.pending(source))

    def test_an_event_from_a_close_waits_for_its_subscribed_bars(self):
        source = Source("AAA 1-HOUR")
        source.timer(CLOSE)
        source.funding(CLOSE)
        source.timer(CLOSE + 30_000_000_000)  # between closes: after the close before it
        source.bar(kline("1-MINUTE", CLOSE))
        self.assertEqual(source.seen, [])
        source.bar(kline("1-HOUR", CLOSE))
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "AAA 1-HOUR", "timer", "funding", "timer"])
        source.funding(CLOSE + MINUTE)  # its minute has not come
        self.assertEqual(source.seen[-1], "timer")
        source.bar(kline("1-MINUTE", CLOSE + MINUTE))  # no hour closes then
        self.assertEqual(source.seen[-2:], ["AAA 1-MINUTE", "funding"])

    def test_a_source_that_handles_no_bar_still_has_its_events_after_the_bars_of_their_close(self):
        """#6801: Live handed it the first close's timer a minute late and every later one before its bar."""
        for handler in (None, lambda source, value: None):
            with self.subTest(on_bar=handler is not None):
                source, handed = Source(), []
                hooks = boundary.callbacks({"on_funding_rate": lambda source, update: source.seen.append("funding"),
                                            **({"on_bar": handler} if handler else {})})
                source._runner_boundary = lambda calls, trigger: [handed.append(trigger) or call() for call, _ in calls]
                for minute in range(3):
                    close = CLOSE + minute * MINUTE
                    self.now = close
                    source.timer(close)
                    hooks["on_funding_rate"](source, SimpleNamespace(ts_event=close))
                    self.assertEqual(source.seen, ["timer", "funding"] * minute, "the bar has not come")
                    value = kline("1-MINUTE", close)
                    hooks.get("on_bar", lambda *_: None)(source, value)
                    self.assertEqual(source.seen, ["timer", "funding"] * (minute + 1))
                    self.assertIs(handed[-1], value)

    def test_nothing_waits_past_the_next_minute_and_a_late_bar_goes_at_once(self):
        source = Source("AAA 1-HOUR")
        source.funding(CLOSE)
        source.bar(kline("1-MINUTE", CLOSE))
        self.assertEqual(source.seen, [])  # Binance never sends this hour's kline
        source.bar(kline("1-MINUTE", CLOSE + MINUTE))
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "funding", "AAA 1-MINUTE"])
        source.bar(kline("1-HOUR", CLOSE))
        self.assertEqual(source.seen[-1], "AAA 1-HOUR")

    def test_a_clock_alert_a_minute_on_hands_a_close_when_nothing_else_comes(self):
        source = Source()
        source.timer(CLOSE)  # its minute never comes, and nothing after it
        self.assertEqual(source.seen, [])
        self.fire(CLOSE + MINUTE)
        self.assertEqual(source.seen, ["timer"])
        self.assertFalse(boundary.pending(source))

    def test_a_type_whose_close_before_did_not_come_is_not_waited_for(self):
        source = Source("AAA 1-HOUR", "BBB 1-HOUR")
        source.bar(kline("1-MINUTE", CLOSE))
        source.bar(kline("1-HOUR", CLOSE))
        self.fire(CLOSE + MINUTE)  # BBB went silent: its hour at CLOSE never comes
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "AAA 1-HOUR"])
        for minute in range(1, 60):
            source.bar(kline("1-MINUTE", CLOSE + minute * MINUTE))
        source.bar(kline("1-MINUTE", CLOSE + HOUR))
        source.bar(kline("1-HOUR", CLOSE + HOUR))  # the next hour's close does not wait for BBB
        self.assertEqual((source.seen[-2:], self.alerts), (["AAA 1-MINUTE", "AAA 1-HOUR"], {}))

    def test_what_closed_before_the_subscription_and_a_back_fill_wait_for_nothing(self):
        source = Source("AAA 1-HOUR", since=CLOSE)
        source.funding(CLOSE)  # its bars closed before the subscription: the warm-up's history held them
        self.assertEqual(source.seen, ["funding"])
        with boundary.passing():
            source.bar(kline("1-HOUR", CLOSE + HOUR))
            source.funding(CLOSE + HOUR)
        self.assertEqual(source.seen, ["funding", "AAA 1-HOUR", "funding"])
        strategy_runtime.klines_of(source)["bars"].discard(f"{AAA}-1-HOUR-LAST-EXTERNAL")
        source.bar(kline("1-MINUTE", CLOSE + 2 * HOUR))
        self.assertEqual(source.seen[-1], "AAA 1-MINUTE")

    def test_a_klines_trades_and_taker_buys_follow_it_whatever_order_the_klines_come_in(self):
        source = Source("AAA 1-HOUR", "AAA 4-HOUR").follow("1-HOUR", "4-HOUR")
        for period in ("4-HOUR", "1-HOUR"):
            source.bar(kline(period, CLOSE))
            source.flow(kline(period, CLOSE))
            source.flow(kline(period, CLOSE))  # sent again
        source.funding(CLOSE)
        self.assertEqual(source.seen, [])
        source.bar(kline("1-MINUTE", CLOSE))
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "AAA 1-HOUR", "1-HOUR flow", "AAA 4-HOUR", "4-HOUR flow", "funding"])
        source.flow(kline("1-HOUR", CLOSE))
        self.assertEqual((len(source.seen), self.alerts, boundary.pending(source)), (6, {}, False))

    def test_a_bar_waits_a_minute_for_its_trades_and_goes_alone(self):
        source = Source("AAA 1-HOUR").follow("1-HOUR")
        source.bar(kline("1-MINUTE", CLOSE))
        source.bar(kline("1-HOUR", CLOSE))
        self.assertTrue(boundary.pending(source))
        self.assertEqual(source.seen, [])
        with mock.patch("sys.stderr", io.StringIO()) as said:
            self.fire(CLOSE + MINUTE)
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "AAA 1-HOUR"])
        self.assertIn("without its trades and taker buys", said.getvalue())
        source.flow(kline("1-HOUR", CLOSE))  # too late: the source had the bar
        self.assertEqual(len(source.seen), 2)

    def test_a_late_bar_still_waits_for_its_trades(self):
        for handed in (True, False):  # its close handed without it, or nothing of it ever waited
            with self.subTest(handed=handed):
                self.alerts.clear()
                source = Source("AAA 1-HOUR").follow("1-HOUR")
                if handed:
                    source.bar(kline("1-MINUTE", CLOSE))
                    self.fire(CLOSE + MINUTE)
                self.now = CLOSE + 90_000_000_000
                before = list(source.seen)
                source.bar(kline("1-HOUR", CLOSE))
                self.assertEqual((source.seen, list(self.alerts)), (before, [self.now + MINUTE]))
                source.flow(kline("1-HOUR", CLOSE))
                self.assertEqual((source.seen, self.alerts), ([*before, "AAA 1-HOUR", "1-HOUR flow"], {}))

    def test_a_source_that_unsubscribes_on_the_bar_gets_nothing_after_it(self):
        source = Source("AAA 1-HOUR").follow("1-HOUR")
        source.deliver = lambda _, value: strategy_runtime.klines_of(source)["flows"].clear()
        source.bar(kline("1-MINUTE", CLOSE))
        strategy_runtime.klines_of(source)["flows"].add(f"{AAA}-1-HOUR-LAST-EXTERNAL")
        source.bar(kline("1-HOUR", CLOSE))
        source.flow(kline("1-HOUR", CLOSE))
        self.assertEqual(source.seen, [])


class ReceiptTests(unittest.TestCase):
    """A source in the native engine, its callbacks in Paper's and Live's order (#6910)."""

    def run_source(self, source_class, hooks=lambda found: found):
        bases = (boundary.Ordered, strategy_runtime.Subscriptions, source_class)
        found = boundary.callbacks(strategy_runtime.guarded_callbacks(source_class))
        combined = boundary.outermost(type("Combined", bases, hooks(found)))
        source = combined(strategy_runtime.source_config(StrategyId("P-1")))
        strategy_runtime.clear_failures()
        self.addCleanup(strategy_runtime.clear_failures)
        with mock.patch.dict(strategy_runtime.STRATEGIES, {str(INSTRUMENT_ID): source}, clear=True), native_engine(source) as engine:
            engine.add_data([item for at in closes(4) for item in native_minute(at)])
            engine.run()
        return source, [(item["stage"], item["exception_type"], item["instrument_id"], item["count"])
                        for item in strategy_runtime.FAILURES]

    def test_a_source_may_keep_a_boundary_of_its_own(self):
        class Ranging(Strategy):
            seen = 0

            def on_start(self):
                self.subscribe_bars(BAR_TYPE)
                self._boundary = None

            def on_bar(self, bar):
                self.seen, self._boundary = self.seen + 1, bar.close
        source, receipts = self.run_source(Ranging)
        self.assertEqual((source.seen, receipts), (4, []))

    def test_an_exception_of_the_runners_own_leaves_a_receipt_and_one_of_the_source_still_leaves_one(self):
        class Plain(Strategy):
            def on_start(self):
                self.subscribe_bars(BAR_TYPE)

            def on_bar(self, bar):
                pass

        class Broken(Plain):
            def on_bar(self, bar):
                raise KeyError("its own")

        def wrapped(found):
            def on_bar(self, bar):
                raise AttributeError("the runner's")
            return {**found, "on_bar": on_bar}
        where = str(INSTRUMENT_ID)
        self.assertEqual(self.run_source(Plain, wrapped)[1], [("on_bar", "AttributeError", where, 4)], "one a bar")
        self.assertEqual(self.run_source(Broken)[1], [("on_bar", "KeyError", where, 4)], "not two a bar")

    def test_what_follows_a_warm_up_read_leaves_a_receipt(self):
        self.addCleanup(strategy_runtime.clear_failures)
        actor, read = SimpleNamespace(read=queue.SimpleQueue()), concurrent.futures.Future()
        warmup_venue.WarmupActor.when_read(actor, read, lambda: {}["begun"], self)
        read.set_result(None)
        with self.assertRaises(KeyError):
            actor.read.get_nowait()()
        self.assertEqual([item["stage"] for item in strategy_runtime.FAILURES], ["warmup_read"])

    def test_the_runners_own_timer_leaves_a_receipt(self):
        timers: dict = {}
        clock = SimpleNamespace(set_time_alert_ns=lambda name, at, callback: timers.setdefault(name, callback))
        self.addCleanup(strategy_runtime.clear_failures)

        def due(_event):
            raise ValueError("late")
        boundary.RunnerClock(clock, self).set_time_alert_ns("runner-x", 1, due)
        with self.assertRaises(ValueError):
            timers["runner-x"](None)
        self.assertEqual([(item["stage"], item["exception_type"]) for item in strategy_runtime.FAILURES],
                         [("set_time_alert_ns:due", "ValueError")])


if __name__ == "__main__":
    unittest.main()
