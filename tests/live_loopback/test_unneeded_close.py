"""Live on the loopback venue when a source's own close meets a fill of its position's stop (#6718): Binance or Nautilus refuses
it, and the run goes on only once the position is flat at Binance and in the native cache. The -2022 is the fake venue's answer;
Binance's own has not been read."""

from decimal import Decimal
import threading
import time
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.venue import Order, now_ms

ONE, KEPT = "BTCUSDT", "ETHUSDT"


class OneWay:
    """Every order request, its answer and every user-stream message takes `ms`, a regular order's request `before` less
    (UnneededCloseTests.close waits that out)."""

    def __init__(self):
        self.ms = self.before = 0.0

    def draw(self, channel: str) -> float:
        if channel == "to POST /fapi/v1/order":
            return (self.ms - self.before) / 1000
        return self.ms / 1000 if channel == "user stream" or "POST /fapi/v1/" in channel and "rder" in channel else 0.0


class UnneededCloseTests(unittest.TestCase):
    def held(self, *symbols) -> Loopback:
        run = self.enterContext(Loopback(wallet="1000", symbols=symbols, delays=OneWay()))
        run.start()
        run.ready()
        for symbol in symbols:
            run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: len(run.venue.open_algos()) == len(symbols), what="each position's stop")
        run.wait(lambda: len(run.native("OrderAccepted")) == 2 * len(symbols), what="the stops heard")
        return run

    def close(self, run, meets, ms: float, before: float, *symbols) -> None:
        """The source closes `symbols` on one bar, with `ms` one way; `meets(symbol)` happens `before` ms before that
        symbol's close arrives, on the close's own thread: a timer that ran late let the close arrive first (#7205)."""
        venue, answer, closing = run.venue, run.venue.answer, set(symbols)
        venue.delays.ms, venue.delays.before = ms, before

        def arriving(method, path, params):
            if (method, path) == ("POST", "/fapi/v1/order") and params["symbol"] in closing:
                closing.remove(params["symbol"])
                meets(params["symbol"])
                time.sleep(before / 1000)
            return answer(method, path, params)
        venue.answer = arriving
        for symbol in symbols:
            run.venue.bar(symbol, TERMS["price"], volume=3)

    def ended(self, run, code: int = 1, left: str = "0") -> None:
        """As every refused order ends a run: it closes the other positions too."""
        self.assertEqual(run.wait_event("stopping", 120)["reason"], "native_order_failure")
        self.assertEqual(run.wait_exit(180), code)
        self.assertEqual([run.venue.position(symbol, "LONG") for symbol in (ONE, KEPT)], [Decimal(left), 0])
        self.assertEqual(run.named("close_unneeded"), [])

    def test_the_run_goes_on_once_the_position_is_flat_on_both_sides(self):
        races = ((5, 2, ("ADAUSDT",)), (40, 21, ("BNBUSDT",)), (150, 70, ("SOLUSDT",)), (40, 30, ("LTCUSDT", "XRPUSDT")))
        run = self.held(KEPT, *(symbol for *_, symbols in races for symbol in symbols))
        for ms, before, symbols in races:
            with self.subTest(ms=ms, before=before, symbols=symbols):
                count = len(run.named("close_unneeded")) + len(symbols)
                self.close(run, lambda symbol: run.venue.trade_at(symbol, "75000"), ms, before, *symbols)
                run.wait(lambda: len(run.named("close_unneeded")) == count or run.named("stopping"), 200, "the verdict")
                self.assertEqual(run.named("stopping"), [])
                self.assertGreater(run.venue.position(KEPT, "LONG"), 0)
        self.assertEqual(len(run.native("OrderRejected") + run.native("OrderDenied")), 5)
        run.stop()
        self.assertEqual((run.wait_exit(180), run.events()[-1]["event"], run.venue.errors), (0, "clean_stop", []))

    def test_a_position_still_open_ends_the_run(self):
        run = self.held(ONE, KEPT)
        run.venue.fail("POST", "/fapi/v1/order", 400, {"code": -2022, "msg": "ReduceOnly Order is rejected."})
        run.venue.bar(ONE, TERMS["price"], volume=3)
        self.ended(run)

    def test_a_partly_filled_stop_ends_the_run(self):
        run = self.held(ONE, KEPT)
        venue = run.venue

        def part(symbol):
            with venue.lock:
                stop = next(algo for algo in venue.algos.values() if algo.symbol == symbol and algo.status == "NEW")
                order = Order(next(venue.ids), stop.client_id, symbol, "SELL", "LONG", "MARKET", stop.quantity, Decimal(0), "GTC", True)
                stop.status, stop.actual_order_id, stop.update_ms = "TRIGGERED", str(order.order_id), now_ms()
                venue._algo_update(stop)
                venue.orders[order.order_id] = order
                venue._order_update(order, "NEW")
                venue._fill(order, Decimal("75000"), maker=False, part=Decimal("0.001"))
        self.close(run, part, 40, 21, ONE)
        self.ended(run)

    def test_a_position_flat_in_the_cache_alone_ends_the_run(self):
        """Something else opened the leg at Binance again."""
        run = self.held(ONE, KEPT)

        def again(symbol):
            run.venue.trade_at(symbol, "75000")
            run.venue.external_fill(symbol, "BUY", "LONG", "0.001")
        self.close(run, again, 40, 21, ONE)
        self.ended(run, 2, "0.001")  # what is not the run's is left

    def test_a_position_flat_at_binance_alone_ends_the_run(self):
        """The user stream lost the stop's fill, and Nautilus's own reads fail."""
        run = self.held(ONE, KEPT)

        def unheard(symbol):
            run.venue.mute_user_streams()
            for path in ("/fapi/v1/userTrades", "/fapi/v1/order", "/fapi/v1/algoOrder"):
                run.venue.fail("GET", path, 503, times=1000)
            run.venue.trade_at(symbol, "75000")
        self.close(run, unheard, 40, 21, ONE)
        self.assertEqual(run.wait_event("stopping", 120)["reason"], "native_order_failure")
        run.venue.clear_faults()
        run.venue.mute_user_streams(False)
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual([run.venue.position(symbol, "LONG") for symbol in run.symbols], [0, 0])

    def test_a_close_the_stops_own_overtakes_fails_no_stop(self):
        run = self.held(ONE, KEPT)
        arrives = threading.Event()
        run.venue.hang("POST", "/fapi/v1/order", arrives)  # the source's close is on its way
        run.venue.bar(ONE, TERMS["price"], volume=3)
        run.wait(lambda: len(run.native("OrderSubmitted")) == 5, what="the source's close sent")
        run.stop()
        run.wait(lambda: not run.venue.position(ONE, "LONG"), what="the stop's close filled")
        arrives.set()
        self.assertEqual((run.wait_exit(180), run.events()[-1]["event"], run.venue.errors), (0, "clean_stop", []))
        [refused] = run.native("OrderRejected")
        self.assertIn("-2022", refused["reason"])
        self.assertEqual([row["client_order_id"] for row in run.named("close_refused")], [refused["client_order_id"]])
        self.assertEqual(([run.venue.position(symbol, "LONG") for symbol in run.symbols], run.venue.open_algos()), ([0, 0], []))

    def test_a_position_the_stop_cannot_close_still_ends_unresolved(self):
        run = self.held(ONE)
        run.venue.fail("POST", "/fapi/v1/order", 400, {"code": -2022, "msg": "ReduceOnly Order is rejected."}, times=1000)
        run.stop()
        self.assertEqual((run.wait_exit(180), run.events()[-1]["event"]), (1, "unresolved"))
        self.assertGreater(len(run.named("close_refused")), 1)  # sent again, and refused each time
        self.assertGreater(run.venue.position(ONE, "LONG"), 0)


if __name__ == "__main__":
    unittest.main()
