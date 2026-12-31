"""Live on the loopback venue when SIGTERM interrupts a run whose source answers an order event with a new entry (#6752): the
entry is denied alone, the position keeps its stop, and the run starts again."""

import threading
import unittest

from tests.live_loopback.harness import SYMBOL, Loopback, needs_redis
from tests.live_loopback.probe_source import SOURCE

AGAIN = '''
    def again(self):
        self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, Quantity.from_str("0.002"), Price.from_str("75000.0")))

    def on_order_canceled(self, event):
        if not self.cache.order(event.client_order_id).is_reduce_only:
            self.again()

    def on_order_filled(self, event):
        if event.order_side == OrderSide.SELL:
            self.again()
'''


@needs_redis
class InterruptedEntryTests(unittest.TestCase):
    def interrupted(self, run) -> None:
        """The start ended as an interruption after one denied entry; the venue saw no entry but the two of the bars."""
        self.assertEqual(run.wait_exit(), 3, run.log()[-3000:])
        self.assertEqual((run.events()[-1]["event"], [row["reason"] for row in run.named("stopping")]), ("interrupted", ["interrupted"]))
        self.assertEqual([row["detail"] for row in run.named("entry_denied")], ["entry_while_interrupted"])
        self.assertEqual([len(run.native(kind)) for kind in ("OrderDenied", "OrderRejected")], [1, 0])
        self.assertEqual((run.named("source_findings")[-1]["entry_gate_findings"], run.venue.errors), (1, []))
        self.assertEqual((len(run.venue.orders), run.venue.open_orders()), (self.placed, []))

    def begin(self, run, entry: bool) -> None:
        run.start()
        run.enter()
        if entry:
            run.venue.bar(SYMBOL, "75900", volume=7)  # rests at 75141, below the stop
            run.wait(run.venue.open_orders, 90, "the resting entry")
            run.wait(lambda: len(run.native("OrderAccepted")) == 3, what="its acceptance")
        self.placed = len(run.venue.orders)

    def test_an_entry_sent_again_as_the_interruption_cancels_it(self):
        with Loopback(wallet="1000", source=SOURCE + AGAIN) as run:
            self.begin(run, True)
            run.interrupt()
            self.interrupted(run)
            self.assertEqual((str(run.venue.position(SYMBOL, "LONG")), len(run.venue.open_algos())), ("0.002", 1))
            run.start()
            self.assertEqual(run.wait_event("held_covered")["holding"], 1)

    def test_an_entry_sent_on_a_fill_of_the_stop_while_the_interruption_waits(self):
        with Loopback(wallet="1000", source=SOURCE + AGAIN.replace("if not self.cache.order(event.client_order_id).is_reduce_only", "if False")) as run:
            self.begin(run, True)
            filled = threading.Event()
            run.venue.hang("DELETE", "/fapi/v1/order", filled)  # the resting entry's cancel is still on its way
            run.interrupt()
            run.wait_event("stopping")
            run.venue.trade_at(SYMBOL, "75200.0")  # the stop, not yet the resting entry
            run.wait_event("entry_denied")
            filled.set()
            self.placed += 1  # the stop's own order
            self.interrupted(run)
            run.start()
            run.wait(lambda: len(run.named("warmup")) == 2, what="the next start's warm-up")
            self.assertEqual(run.named("held"), [])


if __name__ == "__main__":
    unittest.main()
