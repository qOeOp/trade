"""A settlement rc7 cannot book (test_settlement) closes no other contract's position; a close that is none ends the run
as before (#6394). Which closes count is tested in tests/engine/test_live_settlement.py; what the next start does is in
test_settlement_down.py."""

import unittest

from tests.live_loopback.harness import SYMBOL
from tests.live_loopback.test_settlement import OTHER, held


class RefusedSettlementTests(unittest.TestCase):
    def test_a_liquidation_ends_the_run(self):
        run = held(self, SYMBOL, OTHER)
        run.venue.settle(SYMBOL, "75900.123", client_id="autoclose-1", trades=2)
        run.wait_event("protection_missing", timeout=130)
        self.assertEqual(run.wait_exit(180), 1)
        self.assertEqual(run.named("contract_settled"), [])
        self.assertEqual({event["instrument_id"] for event in run.native("PositionClosed")}, {f"{OTHER}-PERP.BINANCE"})
        self.assertEqual(run.venue.position(OTHER, "LONG"), 0)

    def test_a_settlement_of_several_trades_closes_nothing_else(self):
        run = held(self, SYMBOL, OTHER)
        sent = run.venue.requested("POST", "/fapi/v1/order")
        run.venue.settle(SYMBOL, "75900.123", trades=2)
        self.assertEqual(run.wait_exit(130), 3, run.log()[-3000:])  # an interruption: the control starts it again
        self.assertEqual(run.events()[-1]["event"], "interrupted")
        self.assertEqual((len(run.named("contract_settled")), run.named("protection_missing")), (1, []))
        self.assertEqual((run.native("PositionClosed"), run.venue.requested("POST", "/fapi/v1/order")), ([], sent))
        self.assertGreater(run.venue.position(OTHER, "LONG"), 0)
        self.assertEqual([algo.symbol for algo in run.venue.open_algos()], [OTHER])


if __name__ == "__main__":
    unittest.main()
