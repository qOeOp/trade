"""Live on the loopback venue when a protective stop ends while the user stream is down, and nothing tells the run (#6603)."""

import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.test_unread_entries import unanswered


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

    def test_stops_of_positions_closed_at_binance_leave_the_covered_position_open(self):
        """The first of two positions of one contract is closed by its stop, which the native position check drops; the
        other contract's position outside the run, its stop canceled, so no answer closes it in the cache."""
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
                next(stop for stop in run.venue.open_algos() if stop.symbol == other).status = "CANCELED"
                run.venue.external_fill(other, "SELL", "LONG", str(run.venue.position(other, "LONG")))
                run.venue.trade_at(SYMBOL, "75100")  # between the two stops
            self.assertEqual(len(run.venue.open_algos()), 1)
            time.sleep(150)  # past two comparisons, Binance's answers and the 90 seconds without a stop
            self.assertEqual(run.named("stopping"), [])
            self.assertEqual((run.venue.position(SYMBOL, "LONG") * 2, run.venue.position(other, "LONG")), (both, 0))
            self.assertEqual([row["instrument_id"] for row in run.native("PositionClosed")], [f"{SYMBOL}-PERP.BINANCE"])

    def test_an_unheard_stop_is_booked_after_an_outage_and_the_run_goes_on(self):
        """#6679: Nautilus's own reads failed too, so a flat read before the outage and one after it end nothing."""
        with Loopback() as run:
            run.start()
            run.enter()
            with run.venue.lock:
                run.venue.drop_user_streams()
                run.venue.trade_at(SYMBOL, "74000")
            run.wait(lambda: any("positions" in row["found"] for row in run.named("comparison")), what="a flat read")
            with unanswered(run.venue, "GET"):
                time.sleep(27)
            run.wait(lambda: run.named("stopping") or run.native("PositionClosed"), what="the close in the journal")
            self.assertEqual((run.named("stopping"), run.venue.open_algos()), ([], []))


if __name__ == "__main__":
    unittest.main()
