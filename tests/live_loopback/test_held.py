"""Live started again with an open position: the start holds until the position's own stop has filled at Binance,
and the start after that trades (live/README.md, Restarts; #4025)."""

from decimal import Decimal
import time
import unittest

from tests.live_loopback.clock import limit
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
            run.ban_the_way_out("held_flat")
            self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
            self.assertIn("Binance's ban refused", run.log())
            run.venue.clear_faults()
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

    def test_one_failed_native_read_does_not_end_a_start_around_a_position(self):
        """Nautilus reads the positions as it starts; without its one repeat the run would be over, unresolved (#6677)."""
        with Loopback() as run:
            run.start()
            run.enter()
            run.interrupt()
            self.assertEqual(run.wait_exit(), 3)
            run.venue.fail("GET", "/fapi/v2/positionRisk", 503, {"code": -1001, "msg": "Internal error."})
            run.start()
            run.wait_event("held", 90)
            self.assertEqual(([fault["times"] for fault in run.venue.faults], len(run.venue.open_algos())), ([0], 1))

    def test_an_entry_filled_while_the_run_was_down_is_in_the_journal(self):
        """#6578: native startup reconciliation books the fill before any strategy runs, so none is told of it."""
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.bar(SYMBOL, "76000", volume=7)
            run.wait(lambda: run.native("OrderAccepted"), what="the resting entry")
            time.sleep(limit(3, 0))  # its acceptance reaches the native cache
            run.process.kill()
            run.process.wait()
            time.sleep(3)  # its Redis child goes with it
            run.venue.trade_at(SYMBOL, "75000")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), Decimal("0.002"))
            run.start()
            run.wait_event("held")
            (filled,), (opened,) = run.native("OrderFilled"), run.native("PositionOpened")
            self.assertEqual((filled["last_qty"], opened["quantity"], opened["side"]), ("0.002", "0.002", "LONG"))
            self.assertEqual((filled["position_id"], filled["client_order_id"]),
                             (opened["position_id"], opened["opening_order_id"]))


if __name__ == "__main__":
    unittest.main()
