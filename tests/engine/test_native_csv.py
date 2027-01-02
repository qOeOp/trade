"""Native consumers accept complete long position cells in fresh runtime processes, and an order's state rebuilt from its
events is the native order's."""

import random
import subprocess
import sys
import unittest
from pathlib import Path

from nautilus_trader import model
from nautilus_trader.core import UUID4

from engine.native_csv import Replayed


# These consumers normally run in different containers. In-process tests can hide a default
# CSV limit when an earlier ledger read has already raised the process-global setting.
PROBE = r'''
import ast
import csv
import gzip
import io
import sys
import tempfile
from pathlib import Path

payload = "x" * 131073
mode = sys.argv[1]
if mode == "audit":
    from tests.engine.test_native_audit import NativeAuditTests, reports
    case = NativeAuditTests()
    case.setUp()
    try:
        values = reports()
        adjustments = ast.literal_eval(values["positions"][0]["adjustments"])
        adjustments[0]["note"] = payload
        values["positions"][0]["adjustments"] = repr(adjustments)
        result = case.check(values)
        assert result["passed"], result["findings"]
    finally:
        case.doCleanups()
elif mode == "fingerprint":
    from engine.compare import report_fingerprint
    from tests.engine.test_fingerprint import write_reports, fresh_ids
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "reports"
        write_reports(root, fresh_ids())
        path = root / "positions.csv"
        with path.open(newline="") as stream:
            row = next(csv.DictReader(stream))
        row["adjustments"] = repr([{"note": payload}])
        def write():
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
        write()
        first = report_fingerprint(root)
        row["adjustments"] = row["adjustments"].replace("x", "y", 1)
        write()
        second = report_fingerprint(root)
        assert first["positions"] != second["positions"], "long cells must not be truncated"
elif mode == "fingerprint-gzip":
    from engine.compare import _csv_rows
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "exposures.csv.gz"
        with gzip.open(path, "wt", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["payload"])
            writer.writerow([payload])
        assert list(_csv_rows(path)) == [{"payload": payload}]
elif mode == "parity":
    from engine.compare_reports import compare_reports
    from tests.engine.test_compare import _replay
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        left, right = _replay(root / "a", None), _replay(root / "b", None)
        for directory in (left, right):
            with (directory / "positions.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["opening_order_id", "closing_order_id", "ts_opened", "adjustments"])
                writer.writerow(["O-1", "O-2", "2026-01-01", repr([{"note": payload}])])
        assert compare_reports(left, right)["passed"]
elif mode == "ledger":
    from ledger.native_reports import _csv, ExposureRows
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["payload"])
    writer.writerow([payload])
    data = stream.getvalue().encode()
    assert _csv(data) == [{"payload": payload}]
    assert list(ExposureRows(gzip.compress(data))) == [{"payload": payload}]
else:
    raise AssertionError(mode)
'''


class NativeCsvTests(unittest.TestCase):
    def test_long_cells_reach_each_original_consumer_in_a_fresh_process(self):
        for mode in ("audit", "fingerprint", "fingerprint-gzip", "parity", "ledger"):
            with self.subTest(mode=mode):
                found = subprocess.run([sys.executable, "-c", PROBE, mode], capture_output=True, text=True,
                                       cwd=Path(__file__).resolve().parents[2], timeout=30)
                self.assertEqual(found.returncode, 0, found.stdout + found.stderr)


class ReplayedOrderTests(unittest.TestCase):
    """engine.native_csv.Replayed against the native order itself, both given the same events."""

    def test_every_state_is_the_native_orders(self):
        trader, strategy, contract, identity, venue, account = (
            model.TraderId("T-1"), model.StrategyId("S-1"), model.InstrumentId.from_str("BTCUSDT-PERP.BINANCE"),
            model.ClientOrderId("O-1"), model.VenueOrderId("1"), model.AccountId("BINANCE-1"))
        named, late = (trader, strategy, contract, identity), (False, venue, account)
        quantity, price, usdt = model.Quantity.from_str, model.Price.from_str, model.Currency.from_str("USDT")
        make = {
            "OrderSubmitted": lambda at, _: model.OrderSubmitted(*named, account, UUID4(), at, at),
            "OrderAccepted": lambda at, _: model.OrderAccepted(*named, venue, account, UUID4(), at, at, False),
            "OrderTriggered": lambda at, _: model.OrderTriggered(*named, UUID4(), at, at, *late),
            "OrderPendingUpdate": lambda at, _: model.OrderPendingUpdate(*named, account, UUID4(), at, at, False, venue),
            "OrderPendingCancel": lambda at, _: model.OrderPendingCancel(*named, account, UUID4(), at, at, False, venue),
            "OrderModifyRejected": lambda at, _: model.OrderModifyRejected(*named, "r", UUID4(), at, at, *late),
            "OrderCancelRejected": lambda at, _: model.OrderCancelRejected(*named, "r", UUID4(), at, at, *late),
            "OrderUpdated": lambda at, size: model.OrderUpdated(*named, quantity(size), UUID4(), at, at, *late),
            "OrderFilled": lambda at, size: model.OrderFilled(
                *named, venue, account, model.TradeId(str(at)), model.OrderSide.SELL, model.OrderType.STOP_MARKET, quantity(size),
                price("90"), usdt, model.LiquiditySide.TAKER, UUID4(), at, at, False, model.PositionId("P")),
            "OrderCanceled": lambda at, _: model.OrderCanceled(*named, UUID4(), at, at, *late),
            "OrderExpired": lambda at, _: model.OrderExpired(*named, UUID4(), at, at, *late),
            "OrderRejected": lambda at, _: model.OrderRejected(*named, account, "r", UUID4(), at, at, False)}
        reached = set()
        for seed in range(400):
            chosen = random.Random(seed)
            native = model.StopMarketOrder(
                trader_id=trader, strategy_id=strategy, instrument_id=contract, client_order_id=identity, order_side=model.OrderSide.SELL,
                quantity=quantity("3"), time_in_force=model.TimeInForce.GTC, reduce_only=True, quote_quantity=False, init_id=UUID4(),
                ts_init=0, trigger_price=price("90"), trigger_type=model.TriggerType.LAST_PRICE)
            native.apply(model.OrderSubmitted(*named, account, UUID4(), 1, 1))
            replayed, path = Replayed({"type": "OrderInitialized", "client_order_id": "O-1", "strategy_id": "S-1", "instrument_id": "I", "order_side": "SELL",
                                 "order_type": "STOP_MARKET", "quantity": "3", "reduce_only": True}), ["OrderSubmitted"]
            replayed.apply({"type": "OrderSubmitted"})
            for at in range(2, 16):
                kind, size = chosen.choice(list(make)), chosen.choice("123")
                try:
                    native.apply(make[kind](at, size))
                except (ValueError, RuntimeError):
                    continue  # no native history holds it
                path.append(f"{kind} {size}")
                replayed.apply({"type": kind, "order_side": "SELL", "last_qty": size, "quantity": size if kind == "OrderUpdated" else None})
                status = {"OrderPendingUpdate": "PENDING_UPDATE", "OrderPendingCancel": "PENDING_CANCEL", None: replayed.status}[replayed.pending]
                self.assertEqual((status, replayed.quantity, replayed.filled),
                                 (native.status.name, native.quantity.as_decimal(), native.filled_qty.as_decimal()), path)
                reached.add((path[-2].split()[0], kind))
        for late_fill in ("OrderCanceled", "OrderExpired", "OrderPendingCancel"):  # the walks reach what they are for
            self.assertIn((late_fill, "OrderFilled"), reached)
        self.assertLessEqual({("OrderPendingCancel", "OrderPendingCancel"), ("OrderPendingUpdate", "OrderSubmitted")}, reached)

    def test_an_order_works_while_it_is_not_ended_and_has_a_quantity_left(self):
        for kinds, works in ((), False), (("OrderSubmitted",), True), (("OrderSubmitted", "OrderPendingCancel"), True), \
                (("OrderSubmitted", "OrderCanceled"), False), (("OrderSubmitted", "OrderFilled 1"), True), \
                (("OrderSubmitted", "OrderFilled 2"), False), (("OrderSubmitted", "OrderFilled 2", "OrderUpdated 3"), True), \
                (("OrderSubmitted", "OrderFilled 1", "OrderUpdated 1"), False), \
                (("OrderSubmitted", "OrderExpired", "OrderPendingUpdate", "OrderSubmitted"), True), \
                (("OrderPendingCancel", "OrderSubmitted"), True):
            with self.subTest(kinds=kinds):
                replayed = Replayed({"type": "OrderInitialized", "client_order_id": "O", "strategy_id": "S", "instrument_id": "I",
                                     "order_side": "BUY", "order_type": "LIMIT", "quantity": "2", "reduce_only": False})
                for kind, _, size in (kind.partition(" ") for kind in kinds):
                    replayed.apply({"type": kind, "order_side": "BUY", "last_qty": size, "quantity": size or None})
                self.assertEqual(replayed.works, works)
