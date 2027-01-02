"""A run that holds a position renews its own market data connection, on the loopback venue (#7037)."""

from collections import Counter
import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.test_settlement import OTHER


class RenewalTests(unittest.TestCase):
    def test_a_held_run_renews_its_market_data_and_loses_no_kline_no_stop_and_no_later_entry(self):
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER), renew_after=60))
        run.start()
        run.enter()
        run.wait(lambda: run.named("connection_renewed"), 240, "the renewal")
        self.assertIn(int(time.time() % 60), range(20, 46))
        [stop] = run.venue.open_algos()
        run.wait(lambda: run.named("entries_opened"), 120, "entries open again")
        run.venue.bar(OTHER, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == 2, 150, "the next entry's stop")
        self.assertIn(stop, run.venue.open_algos())
        self.assertEqual({row["reason"] for row in run.named("entries_closed")}, {"disconnected"})
        self.assertEqual({row["socket"] for row in run.named("connection_renewed")}, {"BINANCE binance-futures-market-streams"})
        closes = Counter(int(line.split()[2]) for line in run.log().splitlines() if line.startswith("probe bar "))
        self.assertEqual(closes, dict.fromkeys(range(min(closes), max(closes) + 1, 60 * 10**9), 2))  # both contracts', every minute
        run.stop()
        self.assertEqual(run.wait_exit(), 0)
        self.assertEqual(run.events()[-1]["event"], "clean_stop")


if __name__ == "__main__":
    unittest.main()
