"""Live on the loopback venue when a stop's market close fills in part and Binance ends the rest as expired (#6786)."""

from decimal import Decimal
import unittest

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback


class StopCloseExpiredTests(unittest.TestCase):
    def test_the_rest_is_closed_beside_another_position_on_the_same_side(self):
        with Loopback(wallet="1000") as run:
            run.start()
            run.ready()
            for count in (1, 2):
                run.venue.bar(SYMBOL, TERMS["price"], volume=2)
                run.wait(lambda: len(run.venue.open_algos()) == count, what=f"position {count} with its stop")
            self.assertEqual(run.venue.position(SYMBOL, "LONG"), Decimal("0.004"))
            whole, half, cut = run.venue._fill_later, Decimal("0.001"), []

            def expires(order_id, price):
                with run.venue.lock:
                    order = run.venue.orders[order_id]
                    if cut or order.type != "MARKET":
                        return whole(order_id, price)
                    cut.append(order_id)
                    run.venue._fill(order, price, maker=False, part=half)
                    run.venue._expire_later(order_id)

            run.venue._fill_later = expires
            run.stop()
            self.assertEqual(run.wait_exit(120), 0)
            closes = [(order.quantity, order.filled, order.status) for order in run.venue.orders.values() if order.type == "MARKET"]
            self.assertEqual(sorted(closes), sorted([(2 * half, half, "EXPIRED"), (2 * half, 2 * half, "FILLED"), (half, half, "FILLED")]))
            self.assertFalse(run.venue.position(SYMBOL, "LONG"))
            self.assertEqual((run.venue.open_orders(), run.venue.open_algos(), run.venue.errors), ([], [], []))
            self.assertEqual((run.native("OrderRejected"), run.named("unresolved")), ([], []))
            self.assertEqual(run.events()[-1]["event"], "clean_stop")


if __name__ == "__main__":
    unittest.main()
