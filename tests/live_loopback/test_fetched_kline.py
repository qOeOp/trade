"""Live on the loopback venue: klines Binance does not push at a three-minute close, read once from its REST (#6704)."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.test_lost_kline import FOLLOWING
from tests.live_loopback.test_settlement import OTHER, ends_clean

STEP = 180
KLINE = f"{SYMBOL}-PERP.BINANCE-3-MINUTE-LAST-EXTERNAL"
MINUTES = [f"{symbol}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL" for symbol in (SYMBOL, OTHER)]

# test_lost_kline's source on a three-minute kline, which also reads that kline's trades and taker buys and has a native
# indicator on it. It prints of each such kline its close, its instance's contract, how often the native cache holds it,
# whether it is the newest there, and whether the indicator has it.
SOURCE = FOLLOWING.replace("5-MINUTE", "3-MINUTE").replace("        self.subscribe_bars(self.bar_type)\n", """        self.subscribe_bars(self.bar_type)
        from nautilus_trader.indicators import SimpleMovingAverage
        self.average = SimpleMovingAverage(1)
""", 1).replace(f"""        self.subscribe_bars(BarType.from_str("{KLINE}"))
""", f"""        kline = BarType.from_str("{KLINE}")
        self.register_indicator_for_bars(kline, self.average)
        self.subscribe_bars(kline)
        from nautilus_trader.model import DataType
        self.subscribe_data(DataType("BinanceBar", metadata={{"bar_type": str(kline)}}))
""", 1).replace("""        if bar.bar_type != self.bar_type:
            return
""", """        if bar.bar_type != self.bar_type:
            held = [one.ts_event for one in self.cache.bars(bar.bar_type)]
            print(f"probe long {bar.ts_event} {self.iid} {held.count(bar.ts_event)} {held[0] == max(held) == bar.ts_event} "
                  f"{self.average.value == bar.close.as_double()}", flush=True)
            return
""", 1).replace("    def on_bar(self, bar):\n", """    def on_data(self, data):
        print(f"probe flow {data.data.ts_event} {self.iid} {data.data.count}", flush=True)

    def on_bar(self, bar):
""", 1)


def probed(run, kind: str, at: int) -> list[list[str]]:
    """What the instances printed of the kline that closed at `at` (seconds)."""
    rows = [line.split()[2:] for line in run.log().splitlines() if line.startswith(f"probe {kind} ")]
    return sorted(row[1:] for row in rows if int(row[0]) == at * 10**9 - 10**6)


@needs_redis  # what production runs with: rc7 allows less beside a Redis cache than beside one in memory
class FetchedKlineTests(unittest.TestCase):
    def test_klines_lost_at_a_close_are_read_once_and_the_source_decides_on_them(self):
        """#6704: the market stream says nothing around a three-minute close, as while it reconnects."""
        run = self.enterContext(Loopback(wallet="1000", source=SOURCE, symbols=(SYMBOL, OTHER)))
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
        instances = [f"{symbol}-PERP.BINANCE" for symbol in (SYMBOL, OTHER)]
        self.assertEqual(probed(run, "long", close), [[one, "1", "True", "True"] for one in instances])
        self.assertEqual([row[0] for row in probed(run, "flow", close)], instances)
        run.wait(lambda: probed(run, "flow", close + STEP), STEP, "the next kline, pushed")
        self.assertEqual(probed(run, "long", close + STEP), [[one, "1", "True", "True"] for one in instances])
        ends_clean(self, run)

    def test_a_drop_over_a_close_costs_only_the_entry_that_waits_and_entries_open_again(self):
        """A kline read from REST does not reopen entries: the next pushed one does."""
        run = self.enterContext(Loopback(wallet="1000", source=SOURCE, symbols=(SYMBOL, OTHER)))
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
