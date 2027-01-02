"""Live on the loopback venue: klines Binance does not push at a three-minute close, read once from its REST (#6704)."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.test_lost_kline import FOLLOWING
from tests.live_loopback.test_settlement import OTHER, ends_clean

STEP = 180
KLINE = f"{SYMBOL}-PERP.BINANCE-3-MINUTE-LAST-EXTERNAL"
MINUTES = [f"{symbol}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL" for symbol in (SYMBOL, OTHER)]

# test_lost_kline's source on a three-minute kline, which also reads that kline's trades and taker buys. It prints of each
# such kline its close, its instance's contract, how often the native cache holds it, and whether it is the newest there.
SOURCE = FOLLOWING.replace("5-MINUTE", "3-MINUTE").replace(f"""        self.subscribe_bars(BarType.from_str("{KLINE}"))
""", f"""        kline = BarType.from_str("{KLINE}")
        self.subscribe_bars(kline)
        from nautilus_trader.model import DataType
        self.subscribe_data(DataType("BinanceBar", metadata={{"bar_type": str(kline)}}))
""", 1).replace("""        if bar.bar_type != self.bar_type:
            return
""", """        if bar.bar_type != self.bar_type:
            held = [one.ts_event for one in self.cache.bars(bar.bar_type)]
            print(f"probe long {bar.ts_event} {self.iid} {held.count(bar.ts_event)} {held[0] == max(held) == bar.ts_event}", flush=True)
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
        run.opens()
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
        self.assertEqual(probed(run, "long", close), [[one, "1", "True"] for one in instances])
        self.assertEqual([row[0] for row in probed(run, "flow", close)], instances)
        run.wait(lambda: probed(run, "flow", close + STEP), STEP, "the next kline, pushed")
        self.assertEqual(probed(run, "long", close + STEP), [[one, "1", "True"] for one in instances])
        ends_clean(self, run)

    def test_after_a_drop_no_kline_is_read_and_no_entry_made_on_one(self):
        """The minute is pushed again at the close, so entries open within its minute; the three-minute kline is not."""
        run = self.enterContext(Loopback(wallet="1000", source=SOURCE))
        run.start()
        run.ready()
        close = (int(time.time() + 5) // STEP + 1) * STEP
        run.venue.withhold(SYMBOL, "3m")
        run.wait(lambda: time.time() > close - 50, STEP + 10, "the last minute before the close")
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: time.time() > close - 6, what="the close")
        for socket in list(run.venue.market_sockets):
            socket.close()
        run.wait(lambda: run.named("kline_missing"), 90, "the kline missing")
        self.assertEqual((run.named("klines_fetched"), run.venue.requested("POST", "/fapi/v1/order")), ([], 0))
        self.assertEqual(run.named("entries_closed")[0]["reason"], "disconnected")


if __name__ == "__main__":
    unittest.main()
