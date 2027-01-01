"""A stop entry whose trigger the price passed on its way, and a post-only entry that would trade by then, are lost alone; a
position's stop refused so still ends the run, on the loopback venue (#6873; the owner, 2026-12-31)."""

from decimal import Decimal
import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

SYMBOLS = tuple(f"C{number}USDT" for number in range(4))
# 10: a stop entry 1% above the close; 11: a post-only entry 1% below it.
ENTRIES = SOURCE.replace("        elif code in (3, 9):\n", '''        elif code == 10:
            self.submit_order(self.order_factory.stop_market(
                self.iid, OrderSide.BUY, Quantity.from_str("0.002"), Price.from_str(str((close * Decimal("1.01")).quantize(Decimal("0.1"))))))
        elif code == 11:
            self.submit_order(self.order_factory.limit(
                self.iid, OrderSide.BUY, Quantity.from_str("0.002"),
                Price.from_str(str((close * Decimal("0.99")).quantize(Decimal("0.1")))), post_only=True))
        elif code in (3, 9):
''')


class RefusedByPriceTests(unittest.TestCase):
    def test_only_the_entry_is_lost_and_a_refused_stop_of_a_position_ends_the_run(self):
        with Loopback(wallet="5000", symbols=SYMBOLS, source=ENTRIES) as run:
            moves, answer = {}, run.venue.answer  # (contract, side) -> the price it has moved to when the order arrives

            def answered(method, path, params):
                moved = moves.pop((params.get("symbol"), params.get("side")), None) if method == "POST" else None
                if moved is not None:
                    run.venue.last[params["symbol"]] = moved
                return answer(method, path, params)
            run.start()
            run.ready()
            run.venue.answer = answered
            price = Decimal(TERMS["price"])
            run.venue.bar(SYMBOLS[0], price, volume=2)
            run.wait(lambda: run.venue.open_algos(), 120, "a position with its stop")
            [stop] = run.venue.open_algos()
            for number, code, factor, detail, said, kind in ((1, 10, "1.02", "entry_trigger_passed", "-2021", "STOP_MARKET"),
                                                             (2, 11, "0.98", "entry_would_trade", "-5022", "LIMIT")):
                moves[SYMBOLS[number], "BUY"] = (price * Decimal(factor)).quantize(Decimal("0.1"))
                run.venue.bar(SYMBOLS[number], price, volume=code)
                run.wait(lambda count=number: run.named("stopping") or len(run.named("entry_denied")) == count, 120, detail)
                self.assertEqual(run.named("stopping"), [])
                row = run.named("entry_denied")[-1]
                self.assertEqual((row["detail"], row["type"]), (detail, kind))
                self.assertIn(said, row["reason"])
                self.assertEqual([algo.algo_id for algo in run.venue.open_algos()], [stop.algo_id])
                self.assertGreater(run.venue.position(SYMBOLS[0], "LONG"), 0)
            moves[SYMBOLS[3], "SELL"] = (price * Decimal("0.98")).quantize(Decimal("0.1"))  # past the stop of the position it opens
            run.venue.bar(SYMBOLS[3], price, volume=2)
            run.wait_event("stopping", 120, reason="native_order_failure")
            self.assertEqual(len(run.named("entry_denied")), 2)
            run.wait_exit(200)
            self.assertEqual([run.venue.position(symbol, "LONG") for symbol in SYMBOLS], [0] * 4)


if __name__ == "__main__":
    unittest.main()
