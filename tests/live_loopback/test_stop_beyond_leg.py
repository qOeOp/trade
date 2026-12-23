"""Live on the loopback venue when a stop triggers for more than its leg still holds."""

from decimal import Decimal
import unittest

from tests.live_loopback.harness import SYMBOL, Loopback


class StopBeyondLegTests(unittest.TestCase):
    def test_a_stop_left_larger_than_its_leg_closes_the_leg_and_ends_filled(self):
        """#6197: Binance makes the triggered stop's order for what the leg holds. rc7 takes that quantity from the order's
        first update, so its order ends filled, not partly filled with the rest working. What the user stream carries is the
        venue's model: at Binance the order's quantity and fill were read from the order history alone (#5652)."""
        with Loopback() as run:
            run.start()
            run.enter()
            [stop] = run.venue.open_algos()
            run.venue.bar(SYMBOL, "76000", volume=9)  # half closed, the stop left for the whole
            run.wait(lambda: run.venue.position(SYMBOL, "LONG") == Decimal("0.001"), what="half the leg closed")
            self.assertEqual((stop.status, stop.quantity), ("NEW", Decimal("0.002")))
            run.venue.bar(SYMBOL, "75000")
            run.wait(lambda: run.native("PositionClosed"), what="the position closed")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), 0)
            [placed] = [row for row in run.native("OrderInitialized") if row["order_type"] == "STOP_MARKET"]
            changes = [(row["type"], row.get("quantity") or row.get("last_qty")) for row in (
                found["native"] for found in run.named("order")) if row["client_order_id"] == placed["client_order_id"]]
            self.assertEqual(changes[-2:], [("OrderUpdated", "0.001"), ("OrderFilled", "0.001")])
            run.stop()
            self.assertEqual(run.wait_exit(), 0)
            self.assertEqual(run.events()[-1]["event"], "clean_stop")
            self.assertEqual((run.venue.open_orders(), run.venue.open_algos(), run.venue.errors), ([], [], []))
            self.assertEqual([found for found in run.venue.requests if found[2] >= 400], [])


if __name__ == "__main__":
    unittest.main()
