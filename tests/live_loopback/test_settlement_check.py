"""The engine meets a settlement's trade (test_settlement) at a position check before the run may claim it (#6558)."""

from decimal import Decimal
import time
import unittest

from tests.live_loopback.clock import limit
from tests.live_loopback.harness import SYMBOL
from tests.live_loopback.test_settlement import OTHER, checked, ends_clean, held, settled


class SettlementCheckTests(unittest.TestCase):
    def settle(self, before: float, *, lost: bool):
        """Settle one of two contracts so many seconds before a check; the run, and the orders sent until then."""
        run = held(self, SYMBOL, OTHER)
        time.sleep(max(checked(run) - before, 0))
        run.venue.mute_user_streams(lost)
        sent = run.venue.requested("POST", "/fapi/v1/order")
        run.venue.settle(SYMBOL, "75900.123")
        return run, sent

    def other_untouched(self, run, sent: int) -> None:
        self.assertEqual((run.venue.requested("POST", "/fapi/v1/order"), run.venue.position(OTHER, "LONG")),
                         (sent, Decimal("0.002")))

    def test_after_the_stream_reported_it_the_engine_waits_and_books_it(self):
        run, sent = self.settle(7, lost=False)
        settled(self, run, "75900.123")
        time.sleep(limit(40, 0))  # two more checks
        self.assertEqual(run.named("stopping"), [])
        self.other_untouched(run, sent)
        ends_clean(self, run)

    def test_when_the_stream_lost_it_the_start_ends_and_closes_nothing(self):
        run, sent = self.settle(2, lost=True)  # rc7 never books that trade
        self.assertEqual(run.wait_exit(180), 3, run.log()[-3000:])
        self.assertEqual(run.events()[-1]["event"], "interrupted")
        self.assertEqual((len(run.native("PositionOpened")), run.native("PositionClosed")), (2, []))
        self.assertEqual((len(run.named("contract_settled")), run.named("unresolved")), (1, []))
        self.other_untouched(run, sent)


if __name__ == "__main__":
    unittest.main()
