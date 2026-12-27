"""A settlement (test_settlement) made while the run is down, or one that ended its start (#6394)."""

import time
import unittest

from tests.live_loopback.clock import limit
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.test_settlement import OTHER, held, settlement


@needs_redis
class SettledWhileDownTests(unittest.TestCase):
    """The settlement happens while no process of the run hears it. rc7 cannot book it at the next start, which loads
    no contract that is not TRADING: it is recorded, and nothing is closed at market."""

    def restarted(self, *held: str) -> Loopback:
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER)))
        run.start()
        run.ready()
        for symbol in held:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(held), what="each position's stop at the venue")
        run.interrupt()
        self.assertEqual(run.wait_exit(), 3)
        run.venue.set_symbol(SYMBOL, delivery=time.time_ns() // 1_000_000)
        run.venue.settle(SYMBOL, "75900.123")
        time.sleep(6)  # its order counts once it is five seconds old
        run.start()
        run.wait(lambda: run.named("contract_settled"), 120, "the settlement recorded")
        order = settlement(run)
        self.assertEqual((order["symbol"], order["clientOrderId"], order["avgPrice"],
                          [trade["commission"] for trade in order["trades"]]),
                         (SYMBOL, "settlement_autoclose-1", "75900.123", ["0.07590012"]))
        return run

    def ends_flat(self, run: Loopback) -> None:
        self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
        self.assertEqual((len(run.named("venue_flat")), run.named("unresolved"), run.venue.errors), (1, [], []))

    def test_the_only_position(self):
        self.ends_flat(self.restarted(SYMBOL))

    def test_beside_a_position_that_is_held(self):
        self.holds(self.restarted(SYMBOL, OTHER))

    def test_the_start_after_one_of_several_trades(self):
        run = held(self, SYMBOL, OTHER)
        run.venue.settle(SYMBOL, "75900.123", trades=2)
        self.assertEqual(run.wait_exit(130), 3, run.log()[-3000:])
        run.start()
        run.wait_event("held_covered", holding=1)
        run.wait(lambda: len(run.named("contract_settled")) == 2, 120, "the settlement recorded by this start too")
        self.holds(run)

    def holds(self, run: Loopback) -> None:
        """Around OTHER, whose own stop then ends the hold and the run."""
        time.sleep(limit(100, 0))  # past the 90 seconds a position may be without its stop
        self.assertEqual([row["reason"] for row in run.named("stopping")], ["interrupted"])
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER])
        run.venue.trade_at(OTHER, "74000")
        self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "held_flat")
        run.start()
        self.ends_flat(run)


if __name__ == "__main__":
    unittest.main()
