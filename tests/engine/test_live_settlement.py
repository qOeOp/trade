"""What proves that Binance settled a delisted contract (engine.live_settlement, #6394). The runs themselves are in
tests/live_loopback/test_settlement*.py."""

from decimal import Decimal
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.model import PositionSide

from engine import live_settlement
from engine.delisting import UNSCHEDULED_MS
from engine.live_errors import LiveRefusal
from engine.live_venue import BinanceReadOnly

A = "AAAUSDT"


def row(client_id="settlement_autoclose-1", side="SELL", quantity="0.002", status="FILLED", order=5) -> dict:
    return {"orderId": order, "clientOrderId": client_id, "side": side, "executedQty": quantity, "status": status,
            "avgPrice": "90", "updateTime": 1}


def held(side="LONG", quantity="0.002"):
    return SimpleNamespace(side=getattr(PositionSide, side), quantity=SimpleNamespace(as_decimal=lambda: Decimal(quantity)))


class SettlementTests(unittest.TestCase):
    def judged(self, rows, *, trades=None, positions=None, status="SETTLING", at_venue="0") -> tuple[int, bool]:
        """What a read of `rows`, each closed by `trades`, makes a run holding `positions` journal, and claim."""
        def get(path, *, symbol, startTime=None, orderId=None):
            if path == "/fapi/v1/allOrders":
                return rows
            return [{"qty": quantity, "commission": "0.1", "commissionAsset": "USDT"} for quantity in trades or [next(item["executedQty"] for item in rows
                                                                      if item["orderId"] == orderId)]]

        snapshot = {"positions": [{"symbol": A, "positionAmt": at_venue}], "symbols": {A: {"instrument": {"status": status}}}}
        snapshot["settlements"] = live_settlement.read(SimpleNamespace(get=get), snapshot, {A: 1})
        session = SimpleNamespace(settlement=live_settlement.Settlement(delivery={A: 1}), event=mock.Mock(), output=None)
        with mock.patch.object(live_settlement, "claim") as claim, mock.patch.object(live_settlement, "keep"), \
                mock.patch.object(live_settlement, "positions", return_value=[held()] if positions is None else positions):
            live_settlement.prove(session, None, snapshot)
            live_settlement.prove(session, None, snapshot)  # once
        self.assertEqual(session.event.called, live_settlement.booking(session))
        self.assertEqual(live_settlement.unbookable(session), session.event.called and not claim.called)
        return session.event.call_count, claim.call_count == 1

    def test_only_a_whole_settlement_on_a_settling_contract_counts(self):
        both = [row(), row(side="BUY", quantity="0.003", order=6)]
        for name, expected, case in (
                ("settled", (1, True), {"rows": [row()]}),
                ("a dated contract's name", (1, True), {"rows": [row("delivery_autoclose-1")]}),
                ("both legs", (1, True), {"rows": both, "positions": [held("SHORT", "0.003"), held()]}),
                ("beside orders of the run", (1, True), {"rows": [row("x-1", order=4), row()]}),
                ("a liquidation", (0, False), {"rows": [row("autoclose-1")]}),
                ("an ADL", (0, False), {"rows": [row("adl_autoclose-1")]}),
                ("a close by hand", (0, False), {"rows": [row("web_1")]}),
                ("no order", (0, False), {"rows": []}),
                ("an order whose stream report may still come", (0, False),
                 {"rows": [{**row(), "updateTime": time.time_ns() // 10**6}]}),
                ("an order not filled", (0, False), {"rows": [row(status="NEW")]}),
                ("a contract that trades", (0, False), {"rows": [row()], "status": "TRADING"}),
                ("a position still at Binance", (0, False), {"rows": [row()], "at_venue": "0.002"}),
                ("several trades", (1, False), {"rows": [row()], "trades": ["0.001", "0.001"]}),
                ("trades short of the order", (0, False), {"rows": [row()], "trades": ["0.001"]}),
                ("part of the position", (0, False), {"rows": [row(quantity="0.001")]}),
                ("two positions on the leg", (1, False), {"rows": [row()], "positions": [held(quantity="0.001")] * 2}),
                ("two orders on the leg", (1, False),
                 {"rows": [row(quantity="0.001"), row(quantity="0.001", order=6)]}),
                ("two positions short of the order", (0, False), {"rows": [row()], "positions": [held(quantity="0.001")] * 3}),
                ("the other side", (0, False), {"rows": [row(side="BUY")]}),
                ("one of two legs", (0, False), {"rows": [row()], "positions": [held(), held("SHORT", "0.003")]})):
            with self.subTest(name):
                self.assertEqual(self.judged(**case), expected)

    def test_an_unusable_answer_is_a_refused_read(self):
        """Any other error would leave the Observer's tick and end the run."""
        for answer in ({"code": -1003, "msg": "x"}, None, [None], [{"orderId": 5}]):
            with self.subTest(answer=answer), self.assertRaises(LiveRefusal) as caught:
                live_settlement.read(SimpleNamespace(get=lambda path, **_: answer), {"positions": []}, {A: 1})
            self.assertEqual(caught.exception.code, "LIVE_ACCOUNT_RESPONSE")
        unreached = mock.Mock(side_effect=LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503"))
        with self.assertRaises(LiveRefusal) as caught:  # its own code, by which a start is given back (UNREAD)
            live_settlement.read(SimpleNamespace(get=unreached), {"positions": []}, {A: 1})
        self.assertEqual(caught.exception.code, "LIVE_ACCOUNT_UNAVAILABLE")

    def test_an_observation_waits_for_room_for_the_settlement_reads_too(self):
        reader = object.__new__(BinanceReadOnly)
        reader.origin, asked = "o", []
        with mock.patch("engine.rest_pace.room", side_effect=lambda origin, weight: asked.append(weight)):
            for contracts in (0, 1, 2):
                reader.wait_room([A], settlements=contracts)
        self.assertEqual([weight - asked[0] for weight in asked], [0, 18, 36])  # 6 for the orders, 6 for a leg's trades

    def test_the_delisting_time_is_the_latest_reads(self):
        session = SimpleNamespace(settlement=live_settlement.Settlement())
        with mock.patch.object(live_settlement.time, "time_ns", return_value=100_000 * 10**6):
            for when, due in ((104_000, True), (106_000, False), (90_000, True), (UNSCHEDULED_MS, False), (None, False)):
                live_settlement.scheduled(session, A, {"deliveryDate": when})
                self.assertEqual(live_settlement.due(session, A), due, when)

    def test_a_claimed_settlement_not_booked_in_time_ends_the_start(self):
        session = SimpleNamespace(settlement=live_settlement.Settlement(unbooked={A}, claimed={A}, since=100.0))
        for now, over in ((144.0, False), (145.0, True)):
            with mock.patch.object(live_settlement.time, "monotonic", return_value=now):
                self.assertEqual((live_settlement.booking(session), live_settlement.unbookable(session)), (True, over))
        with mock.patch.object(live_settlement, "positions", return_value=[]), \
                mock.patch.object(live_settlement, "claim") as claim:
            live_settlement.follow(session, None)
        self.assertEqual((live_settlement.booking(session), claim.call_args.args), (False, (session, A, False)))


if __name__ == "__main__":
    unittest.main()
