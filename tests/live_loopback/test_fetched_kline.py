"""Live on the loopback venue: klines Binance does not push at a five-minute close, read once from its REST (#6704)."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.test_lost_kline import FOLLOWING, KLINE, STEP
from tests.live_loopback.test_settlement import OTHER, ends_clean

MINUTES = [f"{symbol}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL" for symbol in (SYMBOL, OTHER)]


class FetchedKlineTests(unittest.TestCase):
    def test_klines_lost_at_a_close_are_read_once_and_the_source_decides_on_them(self):
        """#6704: the market stream says nothing around a five-minute close, as while it reconnects."""
        run = self.enterContext(Loopback(wallet="1000", source=FOLLOWING, symbols=(SYMBOL, OTHER)))
        run.start()
        run.ready()
        close = (int(time.time() + 5) // STEP + 1) * STEP
        run.wait(lambda: time.time() > close - 50, STEP + 10, "the last minute before the close")
        for symbol in (SYMBOL, OTHER):
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: time.time() > close - 5, what="the close")
        run.venue.silence_market(True)
        run.wait(lambda: time.time() > close + 5, what="the pushes gone by")
        run.venue.silence_market(False)
        run.wait(lambda: len(run.venue.open_algos()) == 2, 60, "both entries' stops")
        self.assertLess(time.time(), close + 60)
        [fetched] = run.named("klines_fetched")
        self.assertEqual((sorted(fetched["bar_types"]), fetched["unread"], fetched["close_ns"]),
                         (sorted([KLINE, *MINUTES]), [], close * 10**9))
        time.sleep(close + 130 - time.time())  # the pushes go on, and nothing is missing
        self.assertEqual((run.named("entries_closed"), run.named("kline_missing"), run.named("bar_repeated")), ([], [], []))
        ends_clean(self, run)

    def test_a_drop_over_a_close_costs_only_the_entry_that_waits_and_entries_open_again(self):
        """A kline read from REST does not reopen entries: the next pushed one does."""
        run = self.enterContext(Loopback(wallet="1000", source=FOLLOWING, symbols=(SYMBOL, OTHER)))
        run.start()
        run.ready()
        run.venue.bar(OTHER, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), 130, "a position and its stop")
        close = (int(time.time() + 60) // STEP + 1) * STEP
        run.wait(lambda: time.time() > close - 50, STEP + 70, "the last minute before the close")
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: time.time() > close - 3, what="the close")
        run.venue.silence_market(True)
        for socket in list(run.venue.market_sockets):
            socket.close()
        run.wait(lambda: time.time() > close + 5, what="the pushes gone by")
        run.venue.silence_market(False)
        run.wait(lambda: run.named("entries_opened"), 150, "the gate")
        self.assertGreater(run.named("entries_opened")[0]["observed_ns"], (close + 60) * 10**9)
        [fetched], [denied] = run.named("klines_fetched"), run.named("entry_denied")
        self.assertEqual((sorted(fetched["bar_types"]), fetched["unread"]), (sorted([KLINE, *MINUTES]), []))
        self.assertIn(denied["detail"], ("entry_hold_bar", "entry_hold_expired"))
        self.assertEqual([row["reason"] for row in run.named("entries_closed")], ["disconnected"])
        self.assertEqual((run.venue.position(SYMBOL, "LONG"), run.named("stopping")), (0, []))
        self.assertTrue(run.venue.position(OTHER, "LONG"))
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.position(SYMBOL, "LONG"), 130, "the next entry")
        run.stop()
        self.assertEqual(run.wait_exit(120), 0)


if __name__ == "__main__":
    unittest.main()
