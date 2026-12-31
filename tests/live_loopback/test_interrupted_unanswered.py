"""Live on the loopback venue interrupted while Binance has not answered an order's submission (#6605): the run is not over,
and its next start learns what became of the order before it trades, without sending it again."""

import unittest

from engine import live_held, live_session
from tests.live_loopback.harness import SYMBOL, TERMS, Loopback, needs_redis
from tests.live_loopback.test_unknown_submit import UNKNOWN

ORDER, ALGO = ("POST", "/fapi/v1/order"), ("POST", "/fapi/v1/algoOrder")
ASKED = (("GET", "/fapi/v1/order"), ("DELETE", "/fapi/v1/order"), ("DELETE", "/fapi/v1/batchOrders"))
OPEN = ("GET", "/fapi/v1/openOrders")
EXIT = live_session.STOP_GRACE_SECONDS + 60
HOLD = live_held.HELD_READ_SECONDS * live_held.PHANTOM_READS + 60


@needs_redis
class InterruptedUnansweredTests(unittest.TestCase):
    def interrupted(self, run, *, placed, fills=False):
        """Send the entry, answered by nothing, and interrupt the run; at the venue it is `placed` or never arrived."""
        run.start()
        run.ready()
        if placed:
            run.venue.lose(*ORDER)
            run.venue.mute_user_streams()
        else:
            run.venue.fail(*ORDER, 503, UNKNOWN)
            # Binance answers the interruption's cancel: it knows no such order.
        for asked in ASKED if placed else ():
            run.venue.fail(*asked, 503, UNKNOWN, times=10_000)
        run.venue.bar(SYMBOL, TERMS["price"] if fills else "76000", volume=2 if fills else 7)
        run.wait(lambda: run.venue.requested(*ORDER), what="the entry's submission")
        if placed:
            run.venue.fail(*OPEN, 503, UNKNOWN, times=10_000)
        run.interrupt()
        self.assertEqual(run.wait_exit(timeout=EXIT), 3, run.log()[-2000:])
        self.assertEqual(run.events()[-1]["event"], "interrupted")

    def again(self, run):
        run.venue.clear_faults()
        run.venue.mute_user_streams(False)
        run.start()
        run.wait_event("held")

    def once(self, run):
        self.assertEqual(run.venue.requested(*ORDER), 1)

    def test_a_filled_entry_is_held_and_its_missing_stop_reported(self):
        with Loopback() as run:
            self.interrupted(run, placed=True, fills=True)
            self.again(run)
            self.assertEqual(run.named("held_uncovered")[0]["positions"],
                             [{"symbol": SYMBOL, "side": "LONG", "position": "0.002", "stops": "0"}])
            run.wait(lambda: run.native("OrderFilled"), what="the entry's own fill")
            run.interrupt()
            self.assertEqual(run.wait_exit(timeout=EXIT), 3)
            self.once(run)

    def test_a_partly_filled_entry_loses_its_rest_and_is_held(self):
        with Loopback() as run:
            self.interrupted(run, placed=True)
            [order] = run.venue.orders.values()
            with run.venue.lock:
                run.venue._fill(order, order.price, maker=True, part=order.quantity / 2)
            self.again(run)
            run.wait(lambda: order.status == "CANCELED", what="the rest cancelled")
            run.wait(lambda: run.native("OrderFilled"), what="the part's fill")
            self.assertEqual(run.named("held_uncovered")[0]["positions"][0]["position"], "0.001")
            self.once(run)

    def test_an_entry_answered_only_in_the_next_start_is_cancelled_and_the_run_trades_again(self):
        with Loopback() as run:
            self.interrupted(run, placed=True)
            run.venue.clear_faults()
            run.venue.fail(*ASKED[0], 503, UNKNOWN, times=3)
            self.again(run)
            self.assertEqual(run.wait_exit(timeout=HOLD), 3)
            self.assertEqual([order.status for order in run.venue.orders.values()], ["CANCELED"])
            run.start()
            run.wait(lambda: len(run.named("warmup")) == 2, what="the next start's warm-up")
            self.once(run)

    def test_one_that_never_arrived_is_held_and_then_given_up(self):
        with Loopback() as run:
            self.interrupted(run, placed=False)
            self.again(run)
            self.assertEqual(run.wait_exit(timeout=HOLD), 3)
            self.assertEqual(run.events()[-1]["event"], "held_flat")
            run.start()
            run.wait(lambda: len(run.named("started")) == 2, what="a start that trades")
            self.once(run)

    def test_a_second_interruption_during_the_hold_goes_on_and_a_stop_ends_the_run(self):
        with Loopback() as run:
            self.interrupted(run, placed=False)
            self.again(run)
            run.interrupt()
            self.assertEqual(run.wait_exit(timeout=EXIT), 3)
            run.start()
            run.wait(lambda: len(run.named("held")) == 2, what="the hold of the next start")
            run.stop()
            self.assertIn(run.wait_exit(timeout=EXIT), (0, 1))
            self.assertEqual((run.venue.position(SYMBOL, "LONG"), run.venue.open_orders()), (0, []))
            self.once(run)

    def test_an_unanswered_stop_leaves_a_position_the_next_start_reports(self):
        with Loopback() as run:
            run.start()
            run.ready()
            run.venue.fail(*ALGO, 503, UNKNOWN, times=10_000)
            run.venue.bar(SYMBOL, TERMS["price"], volume=2)
            run.wait(lambda: run.venue.requested(*ALGO), what="the stop's submission")
            run.interrupt()
            self.assertEqual(run.wait_exit(timeout=EXIT), 3, run.log()[-2000:])
            self.again(run)
            self.assertEqual(run.named("held_uncovered")[0]["positions"][0]["stops"], "0")
            self.once(run)


if __name__ == "__main__":
    unittest.main()
