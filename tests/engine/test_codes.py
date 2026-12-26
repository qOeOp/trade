"""Every refusal and finding code the runtime package raises is catalogued; the loader, warm-up and
MARK-count refusals behave as their codes say."""

import re
import tempfile
import unittest
from pathlib import Path

import numpy as np
from nautilus_trader.model import InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog

from engine import audit, config, live_errors, load, report, run, warmup
from engine.tracks import TRACKS
from market import instrument, lifecycle, writers
from tests.helpers import refused


ENGINE = Path(__file__).resolve().parents[2] / "engine"
MINUTE, DAY = 60_000, 86_400_000
START = 1_767_225_600_000  # 2026-01-01T00:00:00Z, ms
TERMS = {"price_increment": "0.01", "size_increment": "0.001", "max_quantity": None, "min_quantity": None,
         "min_notional": None, "max_price": None, "min_price": None, "terms_source": "inferred", "observed_at": 0}


class CatalogueTests(unittest.TestCase):
    def raised(self, pattern: str, live: bool | None = None) -> set[str]:
        """The codes `pattern` finds in engine/*.py: in the Live modules (live True), the others (False) or all."""
        found = set()
        for path in ENGINE.glob("*.py"):
            if live is None or path.name.startswith("live") == live:
                found |= set(re.findall(pattern, path.read_text()))
        return found

    def test_every_code_raised_or_reported_is_catalogued(self):
        # The Live modules raise engine.live_errors.LiveRefusal under the name Refusal; the others, config.Refusal.
        live = self.raised(r'Refusal\(\s*"([A-Z_]+)"', live=True)
        self.assertTrue(live)
        self.assertLessEqual(live, live_errors.REFUSALS)
        refusals = self.raised(r'(?:Refusal|_refusal)\(\s*"([A-Z_]+)"', live=False)
        self.assertTrue(refusals)
        self.assertLessEqual(refusals, set(config.REFUSALS))
        self.assertLessEqual({f"{track.code}_{end}" for track in TRACKS.values() for end in ("MISSING", "NOT_SERVED")}
                             - {"QUOTES_NOT_SERVED"}, set(config.REFUSALS))  # no source may ask for quotes
        findings = self.raised(r'finding\(\s*"([A-Z_]+)"')
        self.assertTrue(findings)
        self.assertLessEqual(findings, set(audit.FINDINGS))
        outcomes = self.raised(r'outcome\(\s*"([A-Z_]+)"')
        self.assertEqual(outcomes, set(audit.AUDIT_REFUSALS))
        # the lifecycle refusals the auditor turns into findings keep their codes there
        self.assertLessEqual({code for code in config.REFUSALS if code.startswith("LIFECYCLE_")}, set(audit.FINDINGS))
        with self.assertRaises(KeyError):
            config.Refusal("NOT_A_CODE", "uncatalogued")
        with self.assertRaises(KeyError):
            audit.finding("NOT_A_CODE", "uncatalogued")


def catalog(root: Path, minutes: np.ndarray, days: int = 0, symbol="AAAUSDT") -> dict:
    path = root / symbol
    path.mkdir()
    store = ParquetDataCatalog(str(path))
    native = lifecycle.native_symbol(symbol)
    store.write_instruments([instrument.build_instrument(symbol, TERMS, 2, native, on_grid=True)[0]])
    iid = InstrumentId.from_str(native)
    bars = {"ts_open": START + minutes * MINUTE}
    for name in ("open", "high", "low", "close"):
        bars[name] = np.full(len(minutes), 100 * 10**8, dtype=np.int64)
    bars["volume"] = np.full(len(minutes), 10**4, dtype=np.int64)
    writers.write_marks(store, iid, bars, MINUTE, 8)
    if days:
        daily = {name: np.resize(values[:1], days) for name, values in bars.items()}
        daily["ts_open"] = START - DAY * days + DAY * np.arange(days)
        writers.write_bars(store, f"{iid}-1-DAY-LAST-EXTERNAL", daily, DAY, 2, 3)
    return {"symbol": symbol, "catalog_path": path, "instrument_id": iid, "counts": {"mark": len(minutes)}}


class LoadRefusalTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_a_contract_starts_when_its_declared_history_first_holds_and_none_starts_without_it(self):
        from types import SimpleNamespace
        window = config.parse_window(config.utc_text(START * 10**6), None, config.utc_text((START + 30 * DAY) * 10**6))
        ready = {**catalog(self.root, np.arange(3), days=250, symbol="AAAUSDT"), "episode": None}
        later = {**catalog(self.root, np.arange(3), days=180, symbol="BBBUSDT"), "episode": None}
        later_daily = {name: np.full(30, 100 * 10**8 if name != "volume" else 10**4, dtype=np.int64)
                       for name in ("open", "high", "low", "close", "volume")}
        later_daily["ts_open"] = START + DAY * np.arange(30)
        writers.write_bars(ParquetDataCatalog(str(later["catalog_path"])), f"{later['instrument_id']}-1-DAY-LAST-EXTERNAL",
                          later_daily, DAY, 2, 3)
        never = {**catalog(self.root, np.arange(3), symbol="CCCUSDT"), "episode": None}  # no daily kline: a limitation
        warm = SimpleNamespace(warmup=(("1-DAY", 200),), funding=0)
        stamps = warmup.history_stamps([ready, later, never], window, warm)
        planned, limitations = run.plan_instances([ready, later, never], window, warm, stamps)
        # 200 adjacent daily bars end at START for AAAUSDT, 20 days later for BBBUSDT; it trades from there
        self.assertEqual([(row["symbol"], start) for row, start in planned],
                         [("AAAUSDT", START * 10**6), ("BBBUSDT", (START + 20 * DAY) * 10**6)])
        self.assertEqual(len(limitations), 2)
        self.assertIn("BBBUSDT: its warm-up first holds at 2026-01-21T00:00:00Z", limitations[0])
        self.assertIn("CCCUSDT", limitations[1])
        self.assertEqual(refused(run.plan_instances, [never], window, warm, stamps, error=config.Refusal).code,
                         "WARMUP_INSUFFICIENT")
        self.assertEqual(run.plan_instances([never], window, SimpleNamespace(warmup=(), funding=0), stamps)[1], [])
        # A declared period no contract's export holds a kline of: the market lacks the interval; the refusal names its import.
        none = {**catalog(self.root, np.arange(3), symbol="DDDUSDT"), "episode": None}
        found = refused(warmup.history_stamps, [never, none], window, warm, error=config.Refusal)
        self.assertEqual(found.code, "KLINE_INTERVAL_NOT_HELD")
        self.assertIn("DDDUSDT", str(found))
        self.assertIn("`market import-klines --month YYYY-MM --intervals 1d` for each month from 2025-06 through 2026-01",
                      str(found))
        # A period subscribed without history (count 0) is checked too: Paper and Live would receive its klines.
        alone = SimpleNamespace(warmup=(("1-MINUTE", 0), ("1-DAY", 0)), funding=0)
        found = refused(warmup.history_stamps, [none], window, alone, error=config.Refusal)
        self.assertEqual(found.code, "KLINE_INTERVAL_NOT_HELD")
        self.assertIn("`market import-klines --month YYYY-MM --intervals 1d` for each month from 2026-01", str(found))
        self.assertEqual(set(warmup.history_stamps([later], window, alone)[str(later["instrument_id"])]), {"1-DAY"})

    def test_mark_timestamps_count_distinct_stamps_and_refuse_a_missing_file(self):
        rows = [catalog(self.root, np.arange(0, 30)), catalog(self.root, np.arange(20, 50), symbol="BBBUSDT")]
        self.assertEqual(report.mark_timestamps(rows), 50)
        self.assertEqual(report.mark_timestamps([]), 0)
        empty = self.root / "CCCUSDT"
        empty.mkdir()
        marks = [{"symbol": "CCCUSDT", "catalog_path": empty, "counts": {"mark": 3}}]
        self.assertEqual(refused(report.mark_timestamps, marks, error=config.Refusal).code, "EXPORT_MARKS_UNREADABLE")
        broken = next((rows[0]["catalog_path"] / "data" / "mark_prices").rglob("*.parquet"))
        broken.write_bytes(b"not parquet")
        self.assertEqual(refused(report.mark_timestamps, rows, error=config.Refusal).code, "EXPORT_MARKS_UNREADABLE")

    def test_diagnostics_are_a_json_dict_apart_from_the_native_facts(self):
        class Source:
            def __init__(self, value):
                self.value = value

            def replay_diagnostics(self):
                return self.value
        self.assertEqual(load.diagnostics(Source({"signals": 3})), {"signals": 3})
        for value, code in (([], "DIAGNOSTICS_NOT_DICT"), ({"positions": 1}, "DIAGNOSTICS_RESERVED_KEY"),
                            ({"when": object()}, "DIAGNOSTICS_NOT_JSON")):
            with self.subTest(code=code):
                self.assertEqual(refused(load.diagnostics, Source(value), error=config.Refusal).code, code)


class ReportRefusalTests(unittest.TestCase):
    def test_order_events_and_statistics_refuse_what_they_cannot_hold(self):
        from decimal import Decimal
        from types import SimpleNamespace

        def order(identity, *values):
            return SimpleNamespace(client_order_id=identity,
                                   events=lambda: [SimpleNamespace(to_dict=lambda value=value: value) for value in values])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "order_events.jsonl.gz"
            self.assertEqual(refused(report.write_order_events, [order("O-2", {"a": 1}), order("O-1")], path,
                                     error=config.Refusal).code, "ORDER_WITHOUT_EVENTS")
            self.assertEqual(refused(report.write_order_events, [order("O-1", {"px": float("nan")})], path,
                                     error=config.Refusal).code, "NON_FINITE_EVENT_FIELD")
        day = 86_400 * 10**9
        self.assertEqual(refused(report.summary_statistics, {}, day, day, Decimal(100000), Decimal(100000),
                                 error=config.Refusal).code, "TRADING_WINDOW_EMPTY")
        self.assertEqual(refused(report.summary_statistics, {}, 0, day, Decimal(0), Decimal(100000),
                                 error=config.Refusal).code, "STARTING_BALANCE_NOT_POSITIVE")


    def test_statistics_cover_the_trading_window_and_note_what_cannot_be_computed(self):
        from decimal import Decimal
        day = 86_400 * 10**9
        start, end = 10 * day, 14 * day  # four trading days
        returns = {9 * day: 0.5, 10 * day: 0.01, 11 * day: -0.02, 12 * day: 0.015, 13 * day: 0.0, 14 * day: 0.9}
        found = report.summary_statistics(returns, start, end, Decimal(100000), Decimal(110000))
        self.assertEqual(found["trading_day_count"], 4)  # the warm-up and the return stamped at the end left out
        self.assertEqual((found["trading_window_days"], found["period_return"]), ("4", "0.1"))
        self.assertAlmostEqual(float(found["annual_return"]), 1.1 ** (365 / 4) - 1, places=6)
        self.assertEqual(found["period_end_utc"], "1970-01-15T00:00:00Z")
        self.assertEqual(found["statistics_notes"], [])
        blown = report.summary_statistics({}, start, end, Decimal(100000), Decimal(0))
        self.assertEqual((blown["period_return"], blown["annual_return"], blown["sharpe_365"]), (None, None, None))
        self.assertEqual(len(blown["statistics_notes"]), 2)
