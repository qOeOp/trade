"""Live on the loopback venue when Binance answers a stop's submission with a 429 (#6736): rc7 takes the outcome as
unknown, keeps the stop SUBMITTED and sends it no more."""

import threading
import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

SUBMITS = "        self.submit_order(stop, position_id=position.id)\n"
CLOSES = SOURCE.replace(SUBMITS, SUBMITS + """        self.clock.set_time_alert_ns("own-close", self.clock.timestamp_ns() + 5 * 10**9, lambda _: self.leave(position))

    def leave(self, position):
        self.submit_order(self.order_factory.market(self.iid, OrderSide.SELL, position.quantity, reduce_only=True),
                          position_id=position.id)
""")
STOP = ("POST", "/fapi/v1/algoOrder")


class RefusedStopTests(unittest.TestCase):
    def enter(self, run) -> float:
        """The run fills an entry whose stop fails as the test arranged; when it filled."""
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.position(SYMBOL, "LONG"), 130, "the position")
        return time.time()

    def closes(self, run) -> int:
        return sum(request[:2] == ("POST", "/fapi/v1/order") for request in run.venue.requests) - 1  # the entry

    def test_a_position_whose_stop_binance_does_not_hold_is_closed_after_two_comparisons(self):
        with Loopback(wallet="1000") as run:
            run.start()
            run.ready()
            run.venue.fail(*STOP, 429)
            filled = self.enter(run)
            row = run.wait_event("stopping", 60)
            self.assertEqual(row["reason"], "protection_missing")
            run.wait(lambda: not run.venue.position(SYMBOL, "LONG"), 30, "the close")
            self.assertLess(time.time() - filled, 45)
            run.wait_exit(120)
            self.assertEqual((self.closes(run), run.venue.open_algos()), (1, []))

    def test_failed_comparisons_do_not_count(self):
        with Loopback(wallet="1000") as run:
            run.start()
            run.ready()
            run.venue.fail(*STOP, 429)
            self.enter(run)
            run.venue.fail("GET", "/fapi/v1/openAlgoOrders", 503, times=10_000)
            time.sleep(50)
            self.assertEqual(run.named("stopping"), [])
            self.assertTrue(any("observation" in row["found"] for row in run.named("comparison")))
            run.venue.clear_faults()
            run.wait_event("stopping", 60, reason="protection_missing")
            run.wait_exit(120)
            self.assertEqual((self.closes(run), run.venue.position(SYMBOL, "LONG")), (1, 0))

    def test_a_stop_binance_places_after_the_first_comparison_keeps_the_position(self):
        with Loopback(wallet="1000") as run:
            run.start()
            run.ready()
            placed = threading.Event()
            run.venue.late(*STOP, placed, 429)
            self.enter(run)
            run.wait(lambda: any("in_flight" in row["found"] for row in run.named("comparison")), 60, "a comparison without the stop")
            placed.set()
            time.sleep(100)  # past the 90 seconds without a stop
            self.assertEqual((run.named("stopping"), len(run.venue.open_algos())), ([], 1))
            self.assertTrue(run.venue.position(SYMBOL, "LONG"))

    def test_a_stop_binance_places_once_the_run_stops_leads_to_no_second_close(self):
        with Loopback(wallet="1000") as run:
            run.start()
            run.ready()
            placed = threading.Event()
            run.venue.late(*STOP, placed, 429)
            self.enter(run)
            run.wait_event("stopping", 60, reason="protection_missing")
            placed.set()
            run.wait_exit(120)
            self.assertEqual((self.closes(run), run.venue.position(SYMBOL, "LONG"), run.venue.open_algos()), (1, 0, []))

    def test_a_close_of_the_source_not_yet_filled_is_waited_for(self):
        with Loopback(wallet="1000", source=CLOSES) as run:
            run.start()
            run.ready()
            run.venue.fail(*STOP, 429)
            whole = run.venue._fill_later

            def slowly(order_id, price):
                if run.venue.orders[order_id].side == "SELL":
                    time.sleep(40)  # past the two comparisons that do not list the stop
                whole(order_id, price)

            run.venue._fill_later = slowly
            filled = self.enter(run)
            run.wait(lambda: not run.venue.position(SYMBOL, "LONG"), 60, "the source's close")
            self.assertGreater(time.time() - filled, 40)
            time.sleep(5)
            self.assertEqual((run.named("stopping"), self.closes(run)), ([], 1))


if __name__ == "__main__":
    unittest.main()
