"""An entry the free margin does not cover is lost alone, whoever refuses it, and one whose answer was lost is not taken for
refused, on the loopback venue (#6845; the owner, 2026-12-31)."""

from decimal import Decimal
import unittest

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id as decoded

from tests.live_loopback.harness import TERMS, Loopback

SYMBOLS = tuple(f"C{number}USDT" for number in range(6))


class ShortOfMarginTests(unittest.TestCase):
    def test_only_the_entry_is_lost_and_every_position_keeps_its_stop(self):
        # Each entry is 152.152 USDT: 50.72 of margin for Binance at leverage 3, 15.22 for Nautilus.
        with Loopback(wallet="175", leverage=3, symbols=SYMBOLS) as run:
            run.venue.margin_checked = True
            run.start()
            run.ready()

            def enter(symbol):
                run.venue.bar(symbol, TERMS["price"], volume=2)

            def covered(count):
                held = [symbol for symbol in SYMBOLS if run.venue.position(symbol, "LONG")]
                return len(held) == count and sorted(algo.symbol for algo in run.venue.open_algos()) == held

            def lost(count, reason):
                run.wait(lambda: run.named("stopping") or len(run.named("entry_denied")) == count, 120, reason)
                self.assertEqual(run.named("stopping"), [])
                row = run.named("entry_denied")[-1]
                self.assertEqual(row["detail"], "entry_margin_insufficient")
                self.assertIn(reason, row["reason"])
                self.assertTrue(covered(3))
                return row["client_order_id"] in map(decoded, run.venue.submitted)

            for symbol in SYMBOLS[:4]:  # decided at one close: three fit
                enter(symbol)
            run.wait(lambda: covered(3), 120, "three entries with their stops")
            self.assertTrue(lost(1, "-2019"))
            run.venue.wallet = Decimal("165")  # 12.8 USDT free: the account lost some since
            enter(SYMBOLS[4])
            self.assertFalse(lost(2, "INITIAL_MARGIN_EXCEEDS_FREE_BALANCE"))
            run.venue.wallet = Decimal("1000")
            run.venue.lose("POST", "/fapi/v1/order")  # taken, and its answer lost
            enter(SYMBOLS[5])
            run.wait(lambda: run.named("stopping") or covered(4), 180, "the entry whose answer was lost, with its stop")
            self.assertEqual((run.named("stopping"), len(run.named("entry_denied"))), ([], 2))
            run.stop()
            self.assertEqual(run.wait_exit(200), 0, run.log()[-3000:])
            self.assertEqual(run.events()[-1]["event"], "clean_stop")


if __name__ == "__main__":
    unittest.main()
