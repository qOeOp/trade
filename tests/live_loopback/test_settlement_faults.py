"""A settlement (test_settlement) whose reports the user stream lost, and one while an order is in flight (#6394)."""

import threading
import time
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.test_settlement import LEAD_SECONDS, OTHER, ends_clean, held, settled


class SettlementFaultTests(unittest.TestCase):
    def test_the_user_stream_lost_it_and_the_stop_is_left_in_place(self):
        run = held(self, SYMBOL)
        run.venue.mute_user_streams()
        run.venue.settle(SYMBOL, "75900.123", cancel_stops=False)
        run.wait_event("contract_settled", timeout=60)
        run.venue.mute_user_streams(False)
        settled(self, run, "75900.123")
        run.wait(lambda: not run.venue.open_algos(), what="the source's cancel of the closed position's stop")
        ends_clean(self, run)

    def test_an_order_in_flight_at_the_settlement(self):
        """Binance refuses it. The refused order ends the run, as any does, before the settlement is booked:
        a settlement counts from 5 seconds of age, and the refusal comes at once after it. A later one would race the
        engine's position check, every 30 seconds, which books a proven settlement (#6428)."""
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER)))
        at = (time.time() + LEAD_SECONDS) // 60 * 60 + 72  # 12 seconds after a bar's close: its order is sent before
        run.venue.set_symbol(SYMBOL, delivery=int(at * 1000))
        run.start()
        run.ready()
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), what="the position's stop at the venue")
        self.assertLess(time.time(), at - 40, "the run held its position before the delisting time")
        run.wait(lambda: time.time() >= at - 40, what="the last bar before the delisting time")
        answer = threading.Event()
        run.venue.hang("POST", "/fapi/v1/order", answer)
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: time.time() >= at, what="the delisting time")
        run.wait(lambda: len(run.native("OrderSubmitted")) == 3, what="the second entry sent")
        run.venue.settle(SYMBOL, "75900.123")
        answer.set()
        self.assertEqual(run.wait_event("stopping", timeout=60)["reason"], "native_order_failure")
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
        self.assertEqual(run.named("contract_settled"), [])
        self.assertEqual([(row["native"], row["venue"]) for row in run.named("venue_closed")], [("0.002", "0")])


if __name__ == "__main__":
    unittest.main()
