"""Native parity comparison of two replays."""

import gzip
import json
import tempfile
import unittest
import uuid
from decimal import Decimal
from pathlib import Path

from engine.compare import TABLES as FINGERPRINT_TABLES
from engine.compare_reports import compare_reports
from engine.config import Refusal
from tests.helpers import refused, write_csv


def _replay(root: Path, sharpe) -> Path:
    root.mkdir()
    for name, header in (("orders", "client_order_id,status"), ("fills", "client_order_id,ts_event,last_qty,last_px"),
                         ("positions", "opening_order_id,closing_order_id,ts_opened,adjustments")):
        (root / f"{name}.csv").write_text(header + "\n")
    (root / "account.csv").write_text("ts_event,total\n2026-01-01,100000\n")
    (root / "returns_series.csv").write_text("ts_event_ns,native_return\n0,0.0\n")
    (root / "order_events.jsonl.gz").write_bytes(gzip.compress(json.dumps(
        {"type": "OrderInitialized", "client_order_id": "O-1", "ts_event": 0}).encode() + b"\n", mtime=0))
    (root / "exposures.csv.gz").write_bytes(gzip.compress(
        b"ts_event_ns,position_id,notional_value,unrealized_pnl,realized_pnl\n0,P,5 USDT,0 USDT,0 USDT\n", mtime=0))
    (root / "fill_volumes.csv").write_text("event_id,ts_event_ns,bar_volume\nE-1,0,10\n")
    (root / "summary.json").write_text(json.dumps({
        "engine_version": "2.0.0rc3", "final_equity_usdt": "100000.00000000", "net_change_usdt": "0E-8",
        "period_return": "0E-8", "annual_return": "0E-8", "sharpe_365": sharpe, "closed_trades": 0, "winning_trades": 0}))
    return root


def _hedged_run(root: Path, positions: tuple[str, str], fill_px: str = "104.00", rows_reversed: bool = False) -> Path:
    """Two HEDGING positions, each an entry and its reduce-only stop, as the pinned Nautilus reports them:
    fresh UUID client order, init and event IDs, and the runner's position and venue order IDs."""
    _replay(root, None)
    entries, stops = [str(uuid.uuid4()) for _ in positions], [str(uuid.uuid4()) for _ in positions]
    orders, fills, held = [], [], []
    for index, position in enumerate(positions):
        ts, px = str(1767225719999000000 + index * 60_000_000_000), ("104.00", "103.50")[index]
        orders += [{"client_order_id": entries[index], "instrument_id": "AAAUSDT-PERP.BINANCE", "side": "BUY",
                    "type": "LIMIT", "quantity": "1.000", "price": px, "status": "FILLED", "init_id": str(uuid.uuid4()),
                    "ts_init": ts, "venue_order_id": f"BINANCE-1-{2 * index + 1}", "linked_order_ids": "",
                    "parent_order_id": "", "position_id": position, "last_trade_id": f"T-{index}-001"},
                   {"client_order_id": stops[index], "instrument_id": "AAAUSDT-PERP.BINANCE", "side": "SELL",
                    "type": "STOP_MARKET", "quantity": "1.000", "price": "", "status": "CANCELED",
                    "init_id": str(uuid.uuid4()), "ts_init": ts, "venue_order_id": f"BINANCE-1-{2 * index + 2}",
                    "linked_order_ids": f"['{entries[index]}']", "parent_order_id": entries[index],
                    "position_id": position, "last_trade_id": ""}]
        fills.append({"client_order_id": entries[index], "instrument_id": "AAAUSDT-PERP.BINANCE",
                      "venue_order_id": f"BINANCE-1-{2 * index + 1}", "trade_id": f"T-{index}-001",
                      "order_side": "BUY", "last_qty": "1.000", "last_px": (fill_px, px)[index], "event_id": str(uuid.uuid4()),
                      "ts_event": ts, "position_id": position, "causation_id": str(uuid.uuid4())})
        held.append({"position_id": position, "instrument_id": "AAAUSDT-PERP.BINANCE",
                     "opening_order_id": entries[index], "closing_order_id": "", "ts_opened": ts,
                     "events": f"[{{'client_order_id': '{entries[index]}', 'position_id': '{position}'}}]",
                     "adjustments": "[]", "venue_order_ids": f"['BINANCE-1-{2 * index + 1}']",
                     "trade_ids": f"['T-{index}-001']", "quantity": "1.000"})
    for name, rows in (("orders", orders), ("fills", fills), ("positions", held)):
        write_csv(root / f"{name}.csv", reversed(rows) if rows_reversed else rows)
    return root


class CompareReportsTests(unittest.TestCase):
    def test_reruns_differing_only_in_generated_ids_pass_and_a_changed_fill_price_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            reference = _hedged_run(root / "reference", ("BINANCE-1-1", "BINANCE-1-2"))
            rerun = _hedged_run(root / "rerun", ("BINANCE-1-2", "BINANCE-1-1"), rows_reversed=True)
            changed = _hedged_run(root / "changed", ("BINANCE-1-1", "BINANCE-1-2"), fill_px="104.10")
            same, different = compare_reports(reference, rerun), compare_reports(reference, changed)
        self.assertTrue(same["passed"], same["tables"])
        self.assertFalse(different["passed"])
        self.assertEqual({name for name, table in different["tables"].items() if table["mismatch_count"]}, {"fills"})
        self.assertEqual(different["tables"]["fills"]["first_mismatches"][0]["fields"]["last_px"],
                         {"reference": "104.00", "candidate": "104.10"})

    def test_a_difference_only_in_order_events_exposures_or_fill_volumes_fails(self):
        changes = {"order_events.jsonl.gz": ("OrderInitialized", "OrderUpdated"), "exposures.csv.gz": ("5 USDT", "6 USDT"),
                   "fill_volumes.csv": (",10", ",11")}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            reference = _replay(root / "reference", None)
            recompressed = _replay(root / "recompressed", None)
            exposures = recompressed / "exposures.csv.gz"
            exposures.write_bytes(gzip.compress(gzip.decompress(exposures.read_bytes()), compresslevel=1, mtime=0))
            self.assertTrue(compare_reports(reference, recompressed)["passed"])  # same rows, other gzip bytes
            for file, (old, new) in changes.items():
                with self.subTest(file=file):
                    candidate = _replay(root / file, None)
                    path = candidate / file
                    if file.endswith(".gz"):
                        text = gzip.decompress(path.read_bytes()).decode()
                        path.write_bytes(gzip.compress(text.replace(old, new).encode(), mtime=0))
                    else:
                        path.write_text(path.read_text().replace(old, new))
                    found = compare_reports(reference, candidate)
                    self.assertFalse(found["passed"])
                    self.assertEqual([name for name, table in found["fingerprinted"].items() if not table["equal"]],
                                     [name for name, (table_file, _) in FINGERPRINT_TABLES.items() if table_file == file])

    def test_empty_tables_preserve_nonvolatile_schema_differences(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            left, right = _replay(root / "a", None), _replay(root / "b", None)
            (right / "orders.csv").write_text("client_order_id,status,new_column\n")
            found = compare_reports(left, right)
        self.assertFalse(found["passed"])
        table = found["tables"]["orders"]
        self.assertFalse(table["column_match"])
        self.assertEqual(table["compared_columns"], ["client_order_id", "status"])

    def test_missing_nonkey_columns_report_schema_and_compare_shared_values(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            left, right = _replay(root / "a", None), _replay(root / "b", None)
            (right / "account.csv").write_text("ts_event\n2026-01-02\n")
            for reference, candidate in ((left, right), (right, left)):
                with self.subTest(reference=reference.name):
                    found = compare_reports(reference, candidate)
                    self.assertFalse(found["passed"])
                    table = found["tables"]["account"]
                    self.assertFalse(table["column_match"])
                    self.assertEqual(table["compared_columns"], ["ts_event"])
                    self.assertEqual(table["mismatch_count"], 1)

    def test_volatile_columns_do_not_change_schema_parity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            left, right = _replay(root / "a", None), _replay(root / "b", None)
            (right / "orders.csv").write_text("client_order_id,status,init_id\n")
            found = compare_reports(left, right)
        self.assertTrue(found["passed"])
        self.assertEqual(found["tables"]["orders"]["excluded_columns"], ["init_id"])

    def test_sparse_empty_native_reports_can_be_compared(self):
        from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
        from nautilus_trader.common import LoggerConfig, LogLevel

        from engine.report import orders_with_native_deadlines, readable_empty_report

        engine = BacktestEngine(BacktestEngineConfig(logging=LoggerConfig(stdout_level=LogLevel.OFF)))
        self.addCleanup(engine.dispose)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            left, right = _replay(root / "a", None), _replay(root / "b", None)
            reports = {
                "orders": orders_with_native_deadlines(engine.cache, readable_empty_report(
                    engine.generate_orders_report(), ("status",))),
                "fills": readable_empty_report(engine.generate_fills_report(), ("client_order_id",)),
                "positions": readable_empty_report(engine.generate_positions_report(),
                                                   ("ts_closed", "realized_pnl", "instrument_id")),
            }
            for directory in (left, right):
                for name, report in reports.items():
                    report.to_csv(directory / f"{name}.csv", index=True)
            self.assertTrue(compare_reports(left, right)["passed"])

    def test_zero_trade_replays_with_undefined_sharpe_match(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertTrue(compare_reports(_replay(root / "a", None), _replay(root / "b", None))["passed"])
            found = compare_reports(_replay(root / "c", None), _replay(root / "d", 0.5))
        self.assertFalse(found["passed"])
        self.assertEqual(found["metrics"]["sharpe_365"],
                         {"reference": None, "candidate": 0.5, "within_tolerance": False})

    def test_unreadable_directories_and_tolerances_are_refused(self):
        def code(*args):
            return refused(lambda: compare_reports(*args), error=Refusal).code
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            left, right = _replay(root / "a", None), _replay(root / "b", None)
            self.assertEqual(code(left, root / "absent"), "REPORT_DIR_MISSING")
            self.assertEqual(code(left, root / "a" / ".." / "a"), "SAME_REPORT_DIRECTORY")
            for tolerance in (Decimal(-1), Decimal("NaN"), "x"):
                with self.subTest(tolerance=tolerance):
                    self.assertEqual(code(left, right, tolerance), "INVALID_TOLERANCE")
            (right / "fills.csv").write_text("client_order_id,ts_event\nO-1,0\n")
            self.assertEqual(code(left, right), "REPORT_TABLE_UNREADABLE")  # no last_qty or last_px to sort by
            (right / "fills.csv").unlink()
            self.assertEqual(code(left, right), "REPORT_DIR_MISSING")
            whole, partial = _replay(root / "c", None), _replay(root / "d", None)
            (partial / "fill_volumes.csv").unlink()
            self.assertEqual(code(whole, partial), "REPORT_DIR_MISSING")
