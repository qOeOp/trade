"""Live on the loopback venue: a kline longer than a minute that Binance never delivers, the first after the start. The
source decides on nothing without it, and the run starts again on complete klines."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE
from tests.live_loopback.test_settlement import OTHER, ends_clean

STEP = 300
KLINE = f"{SYMBOL}-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL"
FOLLOWING = SOURCE.replace("class Probe(Strategy):\n", "class Probe(Strategy):\n    WARMUP = {'1-MINUTE': 3, '5-MINUTE': 3}\n\n", 1).replace(
    "        self.subscribe_bars(self.bar_type)\n", f"""        self.subscribe_bars(self.bar_type)
        from nautilus_trader.model import BarType
        self.subscribe_bars(BarType.from_str("{KLINE}"))
""", 1).replace("    def on_bar(self, bar):\n", """    def on_bar(self, bar):
        if bar.bar_type != self.bar_type:
            return
""", 1)


class LostKlineTests(unittest.TestCase):
    def test_no_entry_is_sent_on_a_close_whose_kline_never_came_and_the_run_starts_again(self):
        run = self.enterContext(Loopback(wallet="1000", source=FOLLOWING, symbols=(SYMBOL, OTHER)))
        run.start()
        run.ready()
        close = (int(time.time() + 5) // STEP + 1) * STEP
        run.venue.withhold(SYMBOL, "5m")
        run.wait(lambda: time.time() > close - 50, STEP + 10, "the last minute before the close")
        run.venue.fail("GET", "/fapi/v1/klines", 503)  # nor does Binance's REST give it (engine.live_refetch)
        for symbol in (SYMBOL, OTHER):  # each instance would enter on the close's minute; both follow SYMBOL's kline
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.ban_the_way_out("rewarming")
        self.assertEqual(run.wait_exit(300), 3, run.log()[-3000:])
        self.assertIn("Binance's ban refused", run.log())
        run.venue.clear_faults()
        self.assertEqual(run.events()[-1]["event"], "rewarming")
        [closed], [lost] = run.named("entries_closed"), run.named("kline_missing")
        self.assertEqual((closed["reason"], lost["bar_type"], lost["missing_ns"]),
                         ("bars_missing", KLINE, close * 10**9 - 10**6))
        self.assertEqual((run.venue.requested("POST", "/fapi/v1/order"), run.named("entry_refused")), (0, []))
        run.start()
        run.wait(lambda: len(run.named("warmup")) == 4, 150, "the second warm-up of both contracts")
        at = run.named("warmup")[-1]["at_ns"]
        run.wait(lambda: time.time_ns() > at + 10**9, what="T gone by")
        for symbol in (SYMBOL, OTHER):
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == 2, what="both entries' stops")
        self.assertEqual(len(run.named("entries_closed")), 1)
        ends_clean(self, run)


if __name__ == "__main__":
    unittest.main()
