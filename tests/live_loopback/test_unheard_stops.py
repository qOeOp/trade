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

    def test_filled_stops_leave_the_positions_that_other_stops_cover_open(self):
        """The native position check may drop those fills, so the cache goes on holding what is closed at Binance: all of
        one contract, and the first of two positions of the other."""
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
                run.venue.drop_user_streams()
                run.venue.trade_at(other, "74000")
                run.venue.trade_at(SYMBOL, "75100")  # between the two stops
            self.assertEqual(len(run.venue.open_algos()), 1)
            time.sleep(150)  # past two comparisons and the 90 seconds without a stop
            self.assertEqual(run.named("stopping"), [])
            self.assertEqual((run.venue.position(SYMBOL, "LONG") * 2, run.venue.position(other, "LONG")), (both, 0))


if __name__ == "__main__":
    unittest.main()
