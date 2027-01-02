"""What the account holds that is not the run's costs the run its entries alone until it is gone, on the loopback venue (#6933;
the owner, 2027-01-02): nothing of it is touched, the run's own stop stays at the venue, and entries open again afterwards."""

import unittest

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id as decoded

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback

OTHER, OUTSIDE = "ETHUSDT", "SOLUSDT"


class NotTheRunsTests(unittest.TestCase):
    def refused(self, run, detail: str, symbol: str = OTHER) -> None:
        """The run's next entry is denied alone for `detail`, and its first contract keeps its position and its stop."""
        before = len(run.named("entry_denied"))
        run.venue.bar(symbol, TERMS["price"], volume=2)
        run.wait(lambda: run.named("stopping") or len(run.named("entry_denied")) > before, 120, detail)
        self.assertEqual(run.named("stopping"), [])
        row = run.named("entry_denied")[before]
        self.assertEqual(row["detail"], detail)
        self.assertNotIn(row["client_order_id"], [decoded(sent) for sent in run.venue.submitted])
        self.assertEqual(run.log().count(f"probe denied {row['client_order_id']} "), 1)
        self.assertEqual((str(run.venue.position(SYMBOL, "LONG")), [algo for algo in run.venue.open_algos() if algo.symbol == SYMBOL]),
                         ("0.002", [self.stop]))

    def opens_again(self, run, times: int) -> None:
        run.wait(lambda: run.named("stopping") or len(run.named("entries_opened")) == times, 240, "entries open again")
        self.assertEqual(run.named("stopping"), [])

    def start(self, run) -> None:
        run.start()
        run.enter()
        [self.stop] = run.venue.open_algos()

    def test_an_order_by_hand_on_a_contract_the_run_holds(self):
        with Loopback(symbols=(SYMBOL, OTHER), compare_seconds=600) as run:
            self.start(run)
            manual = run.venue.external_order(SYMBOL, "BUY", "LONG", "0.001", "70000")
            self.refused(run, "foreign")  # its own account read finds it
            self.refused(run, "entry_while_foreign")
            self.assertEqual([(row["reason"], row["symbol"]) for row in run.named("entries_closed")], [("foreign", SYMBOL)])
            self.assertEqual(run.venue.open_orders(), [manual])
            run.venue.external_cancel(manual)
            self.opens_again(run, 1)
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait(lambda: len(run.venue.open_algos()) == 2, 120, "the next entry and its stop")
            run.stop()
            self.assertEqual(run.wait_exit(200), 0, run.log()[-3000:])

    def test_a_position_on_another_contract_then_one_on_a_contract_of_the_run(self):
        with Loopback(symbols=(SYMBOL, OTHER), listed=(OUTSIDE,), compare_seconds=600) as run:
            self.start(run)
            run.venue.external_fill(OUTSIDE, "BUY", "LONG", "0.001")
            self.refused(run, "foreign")
            self.refused(run, "entry_while_foreign")
            self.assertEqual([(row["reason"], row["symbol"]) for row in run.named("entries_closed")], [("foreign", OUTSIDE)])
            self.assertEqual(run.venue.position(OUTSIDE, "LONG"), type(self.stop.quantity)("0.001"))
            run.venue.external_fill(OUTSIDE, "SELL", "LONG", "0.001")
            self.opens_again(run, 1)
            run.venue.external_fill(SYMBOL, "BUY", "LONG", "0.001")  # Binance holds more than the run knows of
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait_event("stopping", 120)
            self.assertNotEqual(run.wait_exit(200), 0)
            self.assertEqual([row["reason"] for row in run.named("stopping")], ["entry_admission_failed"])


if __name__ == "__main__":
    unittest.main()
