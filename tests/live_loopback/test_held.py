"""Live started again with an open position: the start holds until the position's own stop has filled at Binance,
and the start after that trades (live/README.md, Restarts; #4025)."""

from decimal import Decimal
import unittest

from tests.live_loopback.harness import SYMBOL, Loopback, needs_redis


@needs_redis
class HeldTests(unittest.TestCase):
    def test_the_start_after_a_hold_ended_by_its_stop_trades(self):
        with Loopback() as run:
            run.start()
            run.enter()
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3)  # interrupted, its position and stop at Binance
            run.start()  # an open leg: the start holds, with no source
            run.wait_event("held_covered", holding=1)
            run.venue.trade_at(SYMBOL, "74000")  # the stop fills at the venue
            self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
            self.assertEqual(run.events()[-1]["event"], "held_flat")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), Decimal(0))
            run.start()  # flat: this start builds the source again and trades
            run.wait(lambda: len(run.named("warmup")) == 2, what="the third start's warm-up")
            self.assertEqual(run.named("venue_flat"), [])
            run.stop()
            self.assertEqual(run.wait_exit(180), 0, run.log()[-3000:])
            self.assertEqual(run.events()[-1]["event"], "clean_stop")
            self.assertEqual((run.named("unresolved"), run.venue.errors), ([], []))

    def test_a_part_closed_by_hand_while_the_run_was_down(self):
        """Nautilus cannot match it, and still starts: the start holds around what is left."""
        with Loopback() as run:
            run.start()
            run.enter()
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3)
            run.venue.external_fill(SYMBOL, "SELL", "LONG", "0.001")
            seen = run.venue.requested("GET", "/fapi/v2/positionRisk")  # the engine's own reads: at its start, then its checks
            run.start()
            run.wait_event("held_covered", holding=1)
            run.wait(lambda: run.venue.requested("GET", "/fapi/v2/positionRisk") > seen + 3, what="the engine's position checks")
            self.assertEqual(run.named("held_uncovered"), [])
            run.venue.trade_at(SYMBOL, "74000")
            self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
            self.assertEqual((run.events()[-1]["event"], run.venue.position(SYMBOL, "LONG")), ("held_flat", Decimal(0)))


if __name__ == "__main__":
    unittest.main()
