"""A close at Binance that is not a settlement rc7 books whole (test_settlement) ends the run as before: its position
stays without its stop (#6394). Which closes count is tested in tests/engine/test_live_settlement.py."""

import unittest

from tests.live_loopback.harness import SYMBOL
from tests.live_loopback.test_settlement import OTHER, held


class RefusedSettlementTests(unittest.TestCase):
    def refused(self, recorded: int = 0, **settlement) -> None:
        run = held(self, SYMBOL, OTHER)
        run.venue.settle(SYMBOL, "75900.123", **settlement)
        run.wait_event("protection_missing", timeout=130)
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(len(run.named("contract_settled")), recorded)
        self.assertEqual({event["instrument_id"] for event in run.native("PositionClosed")}, {f"{OTHER}-PERP.BINANCE"})
        self.assertEqual(run.venue.position(OTHER, "LONG"), 0)

    def test_a_liquidation_ends_the_run(self):
        self.refused(client_id="autoclose-1")

    def test_a_settlement_of_several_trades_ends_the_run(self):
        self.refused(recorded=1, trades=2)  # rc7 would book the first alone


if __name__ == "__main__":
    unittest.main()
