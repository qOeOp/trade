"""Live on the loopback venue when a stop finds an entry whose outcome comes late or is never heard (#6707): what it fills
is closed once too, or the run ends unresolved."""

from decimal import Decimal
import threading
import unittest

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id as decoded

from engine import live_session
from tests.live_loopback.harness import TERMS
from tests.live_loopback.stop_case import BAD_GATEWAY, HELD, ORDER, OTHER, SOLD, StopCase, three


class StopLateFillTests(StopCase):
    def fills_late(self, target, reached, what):
        """An entry on `target` that Binance places and fills once `reached`: it is closed once too, and nothing stays unknown."""
        with three() as run:
            placed = threading.Event()
            entry = self.enter(run, target, lambda venue: venue.late(*ORDER, placed))
            run.stop()
            run.wait(lambda: reached(run), what=what)
            placed.set()
            run.wait(lambda: any(row["client_order_id"] == entry for row in run.native("OrderFilled")),
                     what="the entry's fill in the run")
            self.assertEqual(run.wait_exit(timeout=2 * live_session.STOP_GRACE_SECONDS + 60), 0)
            self.assertEqual(self.sells(run), {**SOLD, target: SOLD.get(target, 0) + Decimal("0.002")})
            self.assertTrue(self.flat(run))
            self.assertEqual((run.venue.open_orders(), run.venue.open_algos(), run.venue.errors), ([], [], []))
            self.assertEqual(run.native("OrderRejected"), [])
            self.assertEqual(run.events()[-1]["event"], "clean_stop")

    def test_an_entry_that_fills_during_the_closes_is_closed_once_too(self):
        self.fills_late(HELD[0], lambda run: run.venue.requested(*ORDER) > self.posted + 1, "the first close")

    def test_an_entry_that_fills_after_the_closes_is_closed_once_too(self):
        self.fills_late(OTHER, self.flat, "every known position closed")

    def test_a_working_entry_whose_cancel_gets_no_answer_holds_back_no_close(self):
        with three() as run:
            run.start()
            run.ready()
            for symbol in HELD:
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == len(HELD), what="both stops at the venue")
            run.venue.bar(OTHER, TERMS["price"], volume=7)  # rests 1% below
            [resting] = run.wait(run.venue.open_orders, what="the working entry")
            for path in ("/fapi/v1/order", "/fapi/v1/batchOrders", "/fapi/v1/allOpenOrders"):
                run.venue.fail("DELETE", path, 429, times=10_000)
            run.stop()
            run.wait(lambda: self.flat(run), timeout=live_session.STOP_GRACE_SECONDS, what="every position closed")
            self.assertNotEqual(run.wait_exit(timeout=2 * live_session.STOP_GRACE_SECONDS + 60), 0)
            self.assertEqual(self.sells(run), SOLD)
            self.assertEqual(run.venue.open_orders(), [resting])
            # rc7 books it canceled after its own 30 s; the final account read still ends the run unresolved.
            self.assertEqual(run.events()[-1]["event"], "unresolved")

    def test_the_rest_of_an_entry_filled_in_part_is_closed_once_too(self):
        """Its cancels unanswered, it fills the rest once the stop has closed what it had opened."""
        with three() as run:
            run.start()
            run.ready()
            for symbol in HELD:
                run.venue.bar(symbol, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == len(HELD), what="both stops at the venue")
            run.venue.bar(OTHER, TERMS["price"], volume=7)  # rests 1% below
            [entry] = run.wait(run.venue.open_orders, what="the working entry")
            half = Decimal("0.001")
            with run.venue.lock:
                run.venue._fill(entry, entry.price, maker=True, part=half)
            run.wait(lambda: len(run.venue.open_algos()) == len(HELD) + 1, what="the half's stop")
            for path in ("/fapi/v1/order", "/fapi/v1/batchOrders", "/fapi/v1/allOpenOrders"):
                run.venue.fail("DELETE", path, 429, times=10_000)
            run.stop()
            # Before its old stop's cancel is heard, the reopened position's own stop would be refused (engine.order_rules) and the source fail.
            run.wait(lambda: self.flat(run) and len(run.native("OrderCanceled")) == len(HELD) + 1,
                     timeout=live_session.STOP_GRACE_SECONDS, what="every position closed, every stop's cancel heard")
            with run.venue.lock:
                run.venue._fill(entry, entry.price, maker=True)
            self.assertEqual(run.wait_exit(timeout=2 * live_session.STOP_GRACE_SECONDS + 60), 0)
            self.assertEqual(self.sells(run), {**SOLD, OTHER: 2 * half})
            self.assertTrue(self.flat(run))
            self.assertEqual((run.venue.open_orders(), run.venue.open_algos(), run.native("OrderRejected")), ([], [], []))
            self.assertEqual(run.events()[-1]["event"], "clean_stop")

    def test_an_entry_filled_unheard_is_named_with_its_missing_stop(self):
        with three() as run:
            def fault(venue):
                venue.lose(*ORDER)
                venue.fail("GET", "/fapi/v1/order", 503, BAD_GATEWAY, times=10_000)
                venue.unheard.add(OTHER)
            entry = self.enter(run, OTHER, fault)
            run.wait(lambda: run.venue.position(OTHER, "LONG"), what="the entry filled at the venue")
            run.stop()
            self.assertEqual(run.wait_exit(timeout=2 * live_session.STOP_GRACE_SECONDS + 60), 1)
            self.assertEqual(self.sells(run), SOLD)
            self.assertIn(entry, [decoded(order.client_id) for order in run.venue.orders.values()])
            last = run.events()[-1]
            self.assertEqual((last["event"], last["client_order_ids"], last["positions"]), ("unresolved", [entry], [
                {"symbol": OTHER, "side": "LONG", "position": "0.002", "stops": "0"}]))

    def test_control_a_refused_entry_leaves_a_settled_stop(self):
        with three() as run:
            self.enter(run, OTHER, lambda venue: venue.fail(*ORDER, 400, {"code": -2019, "msg": "Margin is insufficient."}))
            self.assertEqual(run.wait_exit(timeout=2 * live_session.STOP_GRACE_SECONDS), 1)  # its rejection stops the run
            self.assertEqual(self.sells(run), SOLD)
            self.assertTrue(self.flat(run))
            self.assertEqual(run.events()[-1]["event"], "clean_stop")


if __name__ == "__main__":
    unittest.main()
