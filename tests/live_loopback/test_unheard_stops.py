"""Live on the loopback venue when a protective stop ends while the user stream is down, and nothing tells the run (#6603)."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback


class UnheardStopTests(unittest.TestCase):
    def test_a_canceled_stop_is_missed_and_the_run_closes_what_is_left_of_its_position(self):
        """The native cache kept the stop as accepted. A part of the leg was closed outside the run meanwhile."""
        with Loopback() as run:
            run.start()
            run.enter()
            with run.venue.lock:
                run.venue.drop_user_streams()
                [stop] = run.venue.open_algos()
                stop.status = "CANCELED"  # its ALGO_UPDATE goes to nobody
                run.venue.external_fill(SYMBOL, "SELL", "LONG", "0.001")
            run.wait_event("stopping", 240, reason="protection_missing")
            run.wait_exit(120)
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)

    def test_filled_stops_are_booked_and_leave_the_positions_that_other_stops_cover_open(self):
        """All of one contract closes at Binance, and the first of two positions of the other. The native position check
        drops those fills; until Binance answers for the stops, the cache goes on holding what they closed."""
        other = "ETHUSDT"
        with Loopback(wallet="1000", symbols=(SYMBOL, other)) as run:
            run.start()
            run.ready()
            for symbol in (SYMBOL, other):
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == 2, what="both stops")
            run.venue.bar(SYMBOL, "75800", volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == 3, what="the second position's stop")
            time.sleep(3)
            both = run.venue.position(SYMBOL, "LONG")
            with run.venue.lock:
                run.venue.fail("GET", "/fapi/v1/algoOrder", 400, {"code": -2013, "msg": "Order does not exist."}, times=1000)
                run.venue.drop_user_streams()
                run.venue.trade_at(other, "74000")
                run.venue.trade_at(SYMBOL, "75100")  # between the two stops
            self.assertEqual(len(run.venue.open_algos()), 1)
            time.sleep(150)  # past two comparisons and the 90 seconds without a stop
            self.assertEqual(run.named("stopping"), [])
            self.assertEqual((run.venue.position(SYMBOL, "LONG") * 2, run.venue.position(other, "LONG")), (both, 0))
            self.assertEqual(run.native("PositionClosed"), [])
            run.venue.clear_faults()
            run.wait(lambda: len(run.native("PositionClosed")) == 2, what="both fills in the native cache")
            run.wait(lambda: run.named("entries_opened"), what="entries opened again")
            run.stop()
            self.assertEqual(run.wait_exit(), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")


if __name__ == "__main__":
    unittest.main()
