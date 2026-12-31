"""The recorded feed's own rules (tests.live_loopback.recorded), on a recording made here."""

import time
import unittest

from tests.live_loopback.recorded import AFTER_MS, MS, PROMPT_MS, Recorded, Recording, longer
from tests.live_loopback.venue import MINUTE_MS

HOUR_MS = 60 * MINUTE_MS
TERMS = {"price_increment": "0.10", "size_increment": "0.001", "min_notional": "50", "max_quantity": "1000",
         "max_market_quantity": "120", "min_price": "1", "max_price": "4529764"}


def recording() -> Recording:
    """The hour that begins in the next minute, of one contract, each minute received 40 seconds after its close."""
    start = (time.time_ns() // MS // HOUR_MS + 1) * HOUR_MS
    found = Recording(start, start + HOUR_MS, {"BTCUSDT": TERMS})
    for n in range(60):
        opens = start + n * MINUTE_MS
        found.klines["BTCUSDT", "1m"][opens] = ("100", "101", "99", "100", "2")
        found.came["BTCUSDT", opens] = (opens + MINUTE_MS + 40_000) * MS
        found.stamped["BTCUSDT", opens] = 9_000 if n == 59 else 30
        found.marks.setdefault("BTCUSDT", {})[opens] = ("100", "100.5")
    found.klines["BTCUSDT", "1h"][start] = longer(list(found.klines["BTCUSDT", "1m"].values()))
    found.funding["BTCUSDT"] = [(start + 30 * MINUTE_MS, "0.0001"), (start + HOUR_MS, "0.0002")]
    return found


class LongerKlineTests(unittest.TestCase):
    def test_it_begins_and_ends_with_a_trade(self):
        quiet, first, last = ("9", "9", "9", "9", "0"), ("10", "12", "10", "11", "1.5"), ("11", "11.5", "10.5", "10.5", "2")
        self.assertEqual(longer([quiet, first, last, ("10.4", "10.4", "10.4", "10.4", "0.000")]), ("10", "12", "10", "10.5", "3.500"))

    def test_without_a_trade_it_is_its_minutes(self):
        self.assertEqual(longer([("9", "9", "9", "9", "0")] * 2), ("9", "9", "9", "9", "0"))


class PlanTests(unittest.TestCase):
    def times(self, **venue) -> tuple[Recording, dict]:
        made = recording()
        exchange = Recorded(made, **venue).start()
        self.addCleanup(exchange.close)
        return made, {(what, opens): at // MS for at, _, _, what, opens in exchange._plan()}

    def test_a_judged_feed_has_no_late_minute(self):
        made, planned = self.times()
        minutes = [at - opens - MINUTE_MS for (what, opens), at in planned.items() if what == "1m"]
        self.assertEqual((len(minutes), min(minutes), max(minutes)), (60, 50, PROMPT_MS))

    def test_as_received_keeps_the_runs_own_times(self):
        made, planned = self.times(as_received=True)
        self.assertEqual({at - opens - MINUTE_MS for (what, opens), at in planned.items() if what == "1m"}, {40_000})

    def test_the_longer_kline_comes_first_or_after_the_settlement(self):
        for order in ("before", "after"):
            made, planned = self.times(longer=order)
            hour, last = planned["1h", made.start], planned["1m", made.end - MINUTE_MS]
            self.assertTrue(hour == last if order == "before" else hour > made.end + AFTER_MS)

    def test_the_first_mark_after_a_settlement_names_it(self):
        made, _ = self.times()
        exchange, at = Recorded(made).start(), made.start + 30 * MINUTE_MS
        self.addCleanup(exchange.close)
        self.assertEqual(exchange.next_settlement("BTCUSDT", at - 1), (at, "0.0001"))
        self.assertEqual(exchange.next_settlement("BTCUSDT", at), (made.end, "0.0002"))


if __name__ == "__main__":
    unittest.main()
