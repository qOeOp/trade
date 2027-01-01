"""Live on the loopback venue when a stop finds an entry Binance never placed, which cannot be proven (#6707, #6771): the positions
the run knows are closed all the same, one close each, and the run ends unresolved, naming the entry."""

import time
import unittest

from engine import live_session
from tests.live_loopback.stop_case import BAD_GATEWAY, HELD, ORDER, OTHER, SOLD, StopCase, three


def never_placed(venue, status, body) -> None:
    venue.fail(*ORDER, status, body)
    venue.fail("GET", "/fapi/v1/allOrders", 503, BAD_GATEWAY, times=10_000)  # one read short of the proof that it is not there


class StopUnknownEntryTests(StopCase):
    def ended(self, run, entry, *, sold):
        """The run ended unresolved for the entry alone: flat at the venue, `sold` in one close a position, no order left."""
        self.assertEqual(run.wait_exit(timeout=2 * live_session.STOP_GRACE_SECONDS + 60), 1)
        self.assertEqual(self.sells(run), sold)
        self.assertTrue(self.flat(run))
        self.assertEqual((run.venue.open_orders(), run.venue.open_algos(), run.venue.errors), ([], [], []))
        self.assertEqual(run.native("OrderRejected"), [])  # no close was refused, so none was sent twice
        last = run.events()[-1]
        self.assertEqual((last["event"], last["client_order_ids"], last["positions"], last["entries"]),
                         ("unresolved", [entry], [], []))
        self.assertIn(entry, run.log())

    def test_the_positions_of_every_contract_are_closed_beside_an_entry_binance_never_placed(self):
        for status, body, target, brake in ((502, BAD_GATEWAY, OTHER, False), (429, None, HELD[0], True)):
            with self.subTest(status=status, target=target), three() as run:
                entry = self.enter(run, target, lambda venue, found=(status, body): never_placed(venue, *found))
                if brake:
                    with run.venue.lock:
                        run.venue.wallet -= 200
                else:
                    run.stop()
                self.assertEqual(run.wait_event("stopping")["reason"], "drawdown" if brake else "requested")
                asked = time.monotonic()
                run.wait(lambda: self.flat(run), what="every position closed")
                self.assertLess(time.monotonic() - asked, live_session.STOP_GRACE_SECONDS)
                self.ended(run, entry, sold=SOLD)

    def test_the_runs_own_bound_closes_them_too(self):
        with three() as run:
            entry = self.enter(run, OTHER, lambda venue: never_placed(venue, 502, BAD_GATEWAY))
            run.wait_event("submission_unresolved", timeout=live_session.SUBMISSION_UNRESOLVED_SECONDS + 60)
            self.ended(run, entry, sold=SOLD)


if __name__ == "__main__":
    unittest.main()
