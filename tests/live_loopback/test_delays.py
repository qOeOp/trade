"""Trades of three contracts while every request, answer and user-stream message is late by a seeded time
(tests.live_loopback.venue.Delays): what one contract's fill, another's account read and a stop's trigger do to each other
when their order changes. No outcome is written per seed; each must keep the same invariants. A seed fixes the delays, not
the threads' order: a race it once showed may need several runs to show again. More seeds than the runner's:

    LOOPBACK_SEEDS="4 5 6" python -m tests.live_loopback.clock --rate 10 -- python -m unittest tests.live_loopback.test_delays
"""

from collections import Counter
from decimal import Decimal
import os
import random
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.venue import Delays

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
MINUTES = 12
COMPARE_SECONDS = 45  # the product compares every 300 s: too seldom to meet a fill in a run this short
SEEDS = os.environ.get("LOOPBACK_SEEDS", "1 2 3").split()  # 2 has met the account read's deadline, 3 the race of #3519


class Delayed(unittest.TestCase):
    def trade(self, seed: str) -> None:
        rng = random.Random(int(seed))
        with Loopback(wallet="1000", symbols=SYMBOLS, delays=Delays(int(seed)), compare_seconds=COMPARE_SECONDS) as run:
            run.start()
            run.ready()
            for symbol in SYMBOLS:
                held = False
                for minute in range(MINUTES):
                    kind = "wait" if minute >= MINUTES - 2 else rng.choice(("enter", "wait") if not held else ("close", "stop", "wait"))
                    if kind == "stop":  # the price falls through the stop, 1% below the entry, and comes back
                        run.venue.bar(symbol, TERMS["price"], low="75000")
                    else:
                        run.venue.bar(symbol, TERMS["price"], volume={"enter": 2, "close": 3, "wait": 1}[kind])
                    held = held if kind == "wait" else kind == "enter"
            run.wait(lambda: not any(run.venue.planned.values()) or run.named("stopping"), MINUTES * 60 + 120, "every minute")
            stopping = run.named("stopping")
            run.stop()
            code = run.wait_exit(600)
            context = f"seed {seed}\n{run.log()[-3000:]}\n{stopping}\n{run.events()[-6:]}"
            if stopping:  # a late account read, or an entry held too long, ends the run (live/README.md): still flat
                refused = run.named("entry_refused")[0]
                self.assertEqual((stopping[0]["reason"], code), ("entry_admission_failed", 1), context)
                self.assertTrue(refused["code"] == "LIVE_OBSERVATION_STALE" or
                                str(refused["detail"]).startswith("entry_hold_"), context)
            else:
                self.assertEqual((run.events()[-1]["event"], code), ("clean_stop", 0), context)
                self.assertGreater(len(run.venue.trades), 3, context)
            self.assertEqual(run.named("unresolved"), [], context)
            self.assertEqual((run.venue.open_orders(), run.venue.open_algos()), ([], []), context)
            self.assertEqual({key: found.amount for key, found in run.venue.positions.items() if found.amount}, {}, context)
            twice = [client for client, count in Counter(run.venue.submitted).items() if count > 1]
            self.assertEqual((twice, run.venue.errors), ([], []), context)
            self.assertEqual([row for row in run.named("entries_closed") if row.get("reason") == "unknown_orders"], [], context)
            filled = sum(Decimal(str(row["last_qty"])) for row in run.native("OrderFilled"))
            self.assertEqual(filled, sum(Decimal(row["qty"]) for row in run.venue.trades), context)


for _seed in SEEDS:
    setattr(Delayed, f"test_seed_{_seed}", lambda self, seed=_seed: self.trade(seed))


if __name__ == "__main__":
    unittest.main()
