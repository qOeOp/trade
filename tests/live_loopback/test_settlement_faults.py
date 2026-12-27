"""A settlement (test_settlement) whose reports the user stream lost, and one while an order is in flight (#6394)."""

from decimal import Decimal
import threading
import time
import unittest

from tests.live_loopback.clock import limit
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback
from tests.live_loopback.test_settlement import OTHER, ends_clean, held, settled

CHECK = "/fapi/v2/positionRisk"  # the engine's position check; the run's own account reads use v3


def checked(run: Loopback) -> float:
    """Wait for a position check of the engine to begin; the seconds since the one before."""
    begun = []
    for _ in range(3):  # the first may be under way
        seen = run.venue.requested("GET", CHECK)
        run.wait(lambda: run.venue.requested("GET", CHECK) > seen, 60, "a position check")
        begun.append(time.monotonic())
    return begun[2] - begun[1]


class SettlementFaultTests(unittest.TestCase):
    def test_the_user_stream_lost_it_and_the_stop_is_left_in_place(self):
        run = held(self, SYMBOL)
        checked(run)  # the next one comes after the claim
        run.venue.mute_user_streams()
        run.venue.settle(SYMBOL, "75900.123", cancel_stops=False)
        run.wait_event("contract_settled", timeout=60)
        run.venue.mute_user_streams(False)
        settled(self, run, "75900.123")
        run.wait(lambda: not run.venue.open_algos(), what="the source's cancel of the closed position's stop")
        ends_clean(self, run)

    def test_a_position_check_comes_before_the_claim(self):
        """#6558: the engine meets the settlement's trade before the run may claim it."""
        for lost, seconds in ((False, 7), (True, 2)):  # before the check; rc7 waits a while after the stream's report
            with self.subTest(lost=lost):
                run = held(self, SYMBOL, OTHER)
                time.sleep(max(checked(run) - seconds, 0))
                run.venue.mute_user_streams(lost)
                sent = run.venue.requested("POST", "/fapi/v1/order")
                run.venue.settle(SYMBOL, "75900.123")
                if lost:  # rc7 never books that trade: the start ends as an interruption
                    self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
                    self.assertEqual(run.events()[-1]["event"], "interrupted")
                    self.assertEqual((len(run.native("PositionOpened")), run.native("PositionClosed")), (2, []))
                    self.assertEqual((len(run.named("contract_settled")), run.named("unresolved")), (1, []))
                else:
                    settled(self, run, "75900.123")
                    time.sleep(limit(40, 0))  # two more checks
                    self.assertEqual(run.named("stopping"), [])
                self.assertEqual((run.venue.requested("POST", "/fapi/v1/order"), run.venue.position(OTHER, "LONG")),
                                 (sent, Decimal("0.002")))
                if not lost:
                    ends_clean(self, run)

    def test_an_order_in_flight_at_the_settlement(self):
        """Binance refuses it. The refused order ends the run, as any does, before the settlement is booked:
        a settlement counts from 5 seconds of age, and the refusal comes at once after it. A later one would race the
        engine's position check, every 20 seconds, which books a proven settlement (#6428)."""
        run = self.enterContext(Loopback(wallet="1000", symbols=(SYMBOL, OTHER)))
        run.start()
        run.ready()
        run.venue.bar(SYMBOL, TERMS["price"], volume=2)
        run.wait(lambda: run.venue.open_algos(), what="the position's stop at the venue")
        at = (time.time() + 60) // 60 * 60 + 72  # 12 seconds after a bar's close: its order is sent before
        run.venue.set_symbol(SYMBOL, delivery=int(at * 1000))
        run.wait_event("delisting_scheduled", timeout=45)
        run.wait(lambda: time.time() >= at - 40, what="the last bar before the delisting time")
        answer = threading.Event()
        run.venue.hang("POST", "/fapi/v1/order", answer)
        run.venue.bar(SYMBOL, TERMS["price"], volume=9)  # an exit: no entry goes out once the delisting is scheduled
        run.wait(lambda: time.time() >= at, what="the delisting time")
        run.wait(lambda: len(run.native("OrderSubmitted")) == 3, what="the exit sent")
        run.venue.settle(SYMBOL, "75900.123")
        answer.set()
        self.assertEqual(run.wait_event("stopping", timeout=60)["reason"], "native_order_failure")
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
        self.assertEqual(run.named("contract_settled"), [])
        self.assertEqual([(row["native"], row["venue"]) for row in run.named("venue_closed")], [("0.002", "0")])


if __name__ == "__main__":
    unittest.main()
