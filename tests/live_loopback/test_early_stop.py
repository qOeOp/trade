"""Live on the loopback venue when an entry fills in several parts within one round trip and its source, which passes over a stop
being canceled, exchanges its stop meanwhile (#6915)."""

from collections import Counter
from decimal import Decimal
import threading
import unittest

from tests.live_loopback.clock import limit
from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

PARTS = {"ADAUSDT": 1, "BNBUSDT": 2, "ETHUSDT": 5, "SOLUSDT": 10}  # one part: as a replay fills it
STOP = ("side", "position_side", "type", "quantity", "trigger", "price", "time_in_force", "reduce_only")
# Command 2 for 0.010: each fill places the position's stop, or cancels one too small for it and places it once that has ended.
REPLACING = SOURCE.replace('Quantity.from_str("0.002")', 'Quantity.from_str("0.010")').replace(
    "    def on_position_opened(self, event):\n        position = self.cache.position(event.position_id)\n", '''    def on_order_filled(self, event):
        if event.order_side == OrderSide.BUY:
            self.protect(event.position_id)

    def on_order_canceled(self, event):
        if position_id := self.cache.position_id(event.client_order_id):
            self.protect(position_id)

    def protect(self, position_id):
        position = self.cache.position(position_id)
        stops = [order for order in self.cache.orders() if self.cache.position_id(order.client_order_id) == position_id
                 and order.is_reduce_only and not order.is_closed and not order.is_pending_cancel]
        if stops and stops[0].quantity < position.quantity:
            self.cancel_order(stops[0].client_order_id)
        if stops or position.is_closed:
            return
''')


class EarlyStopTests(unittest.TestCase):
    def enter(self, symbols, together: bool, cancel=None) -> Loopback:
        """Every contract's entry fills in its parts: the first, then one more each time the contract's stop or the stop's
        cancel has reached Binance, which answers it once the run has handled that part; or `together`, with Binance
        answering the first stop once the run has handled them all. `cancel`: what Binance answers a cancel."""
        run = self.enterContext(Loopback(wallet="5000", symbols=symbols, source=REPLACING))
        venue, answer, whole = run.venue, run.venue.answer, run.venue._fill_later
        asked, handled = ({symbol: threading.Semaphore(0) for symbol in symbols} for _ in range(2))
        parting = {symbol for symbol in symbols if PARTS[symbol] > 1}

        def answered(method, path, params):
            if path.endswith("/algoOrder") and method in ("POST", "DELETE"):
                symbol = params.get("symbol") or next(algo.symbol for algo in venue.algos.values()
                                                      if algo.client_id == params["clientAlgoId"])
                if symbol in parting:
                    asked[symbol].release()
                    handled[symbol].acquire(timeout=limit(None, 150))
                if method == "DELETE" and cancel and not run.named("stopping"):
                    asked[symbol].release(PARTS[symbol])  # the stop stays: the parts left wait for no request
                    return cancel
            return answer(method, path, params)

        def parted(order_id, price):
            order = venue.orders[order_id]
            if order.side == "SELL":
                return whole(order_id, price)
            symbol, parts = order.symbol, PARTS[order.symbol]
            for part in range(1, parts + 1):
                if part > 1 and not together:
                    asked[symbol].acquire(timeout=limit(None, 150))
                with venue.lock:
                    venue._fill(order, price, maker=False, part=Decimal("0.010") / parts)
                if part == parts or part > 1 and not together:
                    # The journal has a fill after what its source did on it.
                    run.wait(lambda: sum(fill["instrument_id"].startswith(symbol) and fill["order_side"] == "BUY"
                                         for fill in run.native("OrderFilled")) == part, what=f"{symbol}'s part {part}")
                    if part == parts:
                        parting.discard(symbol)
                    handled[symbol].release()

        run.start()
        run.ready()
        venue.answer, venue._fill_later = answered, parted
        for symbol in symbols:
            venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: all(venue.position(symbol, "LONG") == Decimal("0.010") for symbol in symbols), what="every entry, whole")
        return run

    def exchange(self, together: bool) -> Loopback:
        """Each position ends with exactly the one stop an entry in one part gets, and the run goes on."""
        run = self.enter(tuple(PARTS), together)
        stops = lambda: sorted((algo.symbol, *(getattr(algo, name) for name in STOP)) for algo in run.venue.open_algos())
        run.wait(lambda: run.named("stopping") or [(row[0], row[4]) for row in stops()] ==
                 [(symbol, Decimal("0.010")) for symbol in sorted(PARTS)], what="each position's whole stop")
        self.assertEqual(run.named("stopping"), [])
        self.assertEqual({row[1:] for row in stops()}, {stops()[0][1:]})
        self.assertEqual(run.native("OrderCancelRejected"), [])
        run.stop()
        self.assertEqual((run.wait_exit(), run.events()[-1]["event"], run.venue.errors), (0, "clean_stop", []))
        return run

    def test_a_part_during_each_stop_and_each_cancel(self):
        """Parts 2, 4, ... come before Binance has taken the stop, whose cancel waits; parts 3, 5, ... before it has canceled it,
        and the new stop is denied."""
        run = self.exchange(together=False)
        self.assertEqual(Counter(row["symbol"] for row in run.named("stop_denied")), {"ETHUSDT": 2, "SOLUSDT": 4})
        self.assertEqual(len(run.named("stop_cancel_held")), 1 + 2 + 5)

    def test_every_part_at_one_moment(self):
        run = self.exchange(together=True)
        self.assertEqual((len(run.named("stop_cancel_held")), run.named("stop_denied")), (3, []))

    def test_a_cancel_binance_refuses_leaves_the_position_to_the_stop_check(self):
        run = self.enter(("ETHUSDT",), False, (400, {"code": -2011, "msg": "Unknown order sent."}))
        self.assertEqual(run.wait_event("stopping", 150)["reason"], "protection_missing")
        self.assertTrue(run.named("stop_denied"))
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(run.venue.position("ETHUSDT", "LONG"), 0)


if __name__ == "__main__":
    unittest.main()
