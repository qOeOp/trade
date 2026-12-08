"""Paper's and Live's order at a minute's close is the replay's (engine.boundary)."""
import unittest
from types import SimpleNamespace
from unittest import mock

from nautilus_trader.model import BarType
from nautilus_trader.trading import Strategy

from engine import boundary, strategy as strategy_runtime

MINUTE, HOUR = 60_000_000_000, 3_600_000_000_000
AAA, BBB = "AAAUSDT-PERP.BINANCE", "BBBUSDT-PERP.BINANCE"
CLOSE = 10 * HOUR  # a close of the minute, the hour and the four hours


def kline(period: str, close: int, iid: str = AAA):
    return SimpleNamespace(bar_type=BarType.from_str(f"{iid}-{period}-LAST-EXTERNAL"), ts_event=close - 1_000_000)


class Source:
    def __init__(self, *kinds: str, since: int = CLOSE - 1):
        """Subscribed at `since`: by default each type's first close after it is CLOSE."""
        self.seen: list[str] = []
        for kind in ("AAA 1-MINUTE", *kinds):
            iid, period = kind.split()
            boundary.subscribed(self, BarType.from_str(f"{iid}USDT-PERP.BINANCE-{period}-LAST-EXTERNAL"), since)

    def deliver(self, source, value):
        self.seen.append(str(value.bar_type)[:3] + " " + str(value.bar_type).split("BINANCE-")[1].removesuffix(
            "-LAST-EXTERNAL"))

    def bar(self, value):
        boundary.bar(self, value, self.deliver)

    def funding(self, at: int):
        boundary.event(self, at, lambda: self.seen.append("funding"))

    def timer(self, at: int):
        boundary.timer(self, lambda event: self.seen.append("timer"))(SimpleNamespace(ts_event=at))


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.alerts: dict = {}
        clock = SimpleNamespace(set_time_alert_ns=lambda name, at, callback: self.alerts.setdefault(at, callback),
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

    def test_the_first_close_after_a_subscription_waits_for_each_type(self):
        source = Source("AAA 1-HOUR", "AAA 4-HOUR")  # subscribed just now: its warm-up history held the close before
        source.funding(CLOSE)
        source.bar(kline("1-MINUTE", CLOSE))
        source.bar(kline("4-HOUR", CLOSE))
        self.assertEqual(source.seen, [])
        source.bar(kline("1-HOUR", CLOSE))
        self.assertEqual(source.seen, ["AAA 1-MINUTE", "AAA 1-HOUR", "AAA 4-HOUR", "funding"])

    def test_a_close_handed_before_its_alert_cancels_it(self):
        source = Source("AAA 1-HOUR")
        source.bar(kline("1-MINUTE", CLOSE))
        self.assertEqual(list(self.alerts), [CLOSE + MINUTE])
        source.bar(kline("1-HOUR", CLOSE))
        self.assertEqual((source.seen, self.alerts), (["AAA 1-MINUTE", "AAA 1-HOUR"], {}))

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
        boundary.unsubscribed(source, BarType.from_str(f"{AAA}-1-HOUR-LAST-EXTERNAL"))
        source.bar(kline("1-MINUTE", CLOSE + 2 * HOUR))
        self.assertEqual(source.seen[-1], "AAA 1-MINUTE")


if __name__ == "__main__":
    unittest.main()
