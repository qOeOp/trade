"""Live on the loopback venue: two runs, each its own account, behind one IP that Binance gives 2,400 request weight a minute (#6758)."""

import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE, one_by_one

SYMBOLS = tuple(f"C{number:02}USDT" for number in range(10))


class SharedIpTests(unittest.TestCase):
    def test_two_runs_that_enter_in_one_minute_are_refused_nothing(self):
        """Each keeps to its own 1,650; together ten entries each, every one with a read of its own, are more than the IP has, so some wait for a later minute."""
        runs = [self.enterContext(Loopback(wallet="1000", symbols=SYMBOLS, source=one_by_one(SOURCE))) for _ in range(2)]
        shared = runs[1].venue.weight = runs[0].venue.weight
        for run in runs:
            run.start()
        for run in runs:
            run.ready()
        runs[0].wait(lambda: 5 < time.time() % 60 < 50, 70, "both to hear the next close")
        close = (int(time.time()) // 60 + 1) * 60
        for run in runs:
            for symbol in SYMBOLS:
                run.venue.bar(symbol, TERMS["price"], volume=2)
        for run in runs:
            run.wait(lambda run=run: len(run.venue.open_algos()) == len(SYMBOLS), 300, "every entry's stop")
        self.assertLess(time.time(), close + 260)
        self.assertEqual(shared.refused, [])
        self.assertGreater(time.time(), close + 60)  # a run alone is done by then: the two did meet
        for run in runs:
            self.assertEqual(run.named("entry_denied"), [])
        for run in runs:  # one at once, in the minute of the last entries: room for both to stop in one minute is not kept
            run.stop()
            self.assertEqual(run.wait_exit(180), 0)
            time.sleep(61 - time.time() % 60)
        self.assertEqual(shared.refused, [])


if __name__ == "__main__":
    unittest.main()
