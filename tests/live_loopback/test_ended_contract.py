"""Live on the loopback venue: a missing bar in a run with a contract that does not trade (#6402). The run starts again
to warm up without a contract Binance has delisted for good; test_paused_contract has one that only paused."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE
from tests.live_loopback.test_settlement import OTHER, ends_clean

WARMED = SOURCE.replace("class Probe(Strategy):\n", "class Probe(Strategy):\n    WARMUP = {'1-MINUTE': 3}\n\n", 1)
assert WARMED != SOURCE


def halted(case, **symbol) -> Loopback:
    """A flat run, its SYMBOL no longer TRADING, that has just missed a bar."""
    run = case.enterContext(Loopback(wallet="1000", source=WARMED, symbols=(SYMBOL, OTHER)))
    run.start()
    run.ready()
    run.venue.set_symbol(SYMBOL, **symbol)
    run.venue.bar(OTHER, TERMS["price"], volume=2)  # an entry's own account read shows SYMBOL's status
    run.wait(lambda: run.named("entries_closed"), what="entries on SYMBOL closed")
    run.wait(lambda: run.venue.open_algos(), what="the entry's stop at the venue")
    run.venue.bar(OTHER, TERMS["price"], volume=3)
    run.wait(lambda: not run.venue.open_algos(), what="the position closed")
    run.venue.silence_market()
    time.sleep(61)
    run.venue.silence_market(False)
    run.wait(lambda: [row for row in run.named("entries_closed") if row["reason"] == "bars_missing"],
             what="the missing bar")
    return run


def warms_up_again(case, run: Loopback) -> None:
    case.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
    case.assertEqual(run.events()[-1]["event"], "rewarming")
    run.start()


class EndedContractTests(unittest.TestCase):
    def test_it_starts_again_without_a_contract_delisted_for_good(self):
        run = halted(self, status="SETTLING", delivery=time.time_ns() // 1_000_000)
        warms_up_again(self, run)
        run.wait(lambda: len(run.named("warmup")) == 3, 150, "the warm-up of OTHER alone")
        at = run.named("warmup")[-1]["at_ns"]
        run.wait(lambda: time.time_ns() > at + 10**9, what="T gone by")
        run.venue.bar(OTHER, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), what="the next entry's stop")
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER])
        self.assertEqual(run.named("warmup_refused"), [])
        ends_clean(self, run)


if __name__ == "__main__":
    unittest.main()
