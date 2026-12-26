"""The premium index in a replay (engine.index_klines): exported with --premium-index from a market directory, a source gets each
stored close 5 minutes after it as exact custom data, and nothing of it otherwise."""

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

import numpy as np

from engine import index_klines, load, run
from engine.config import ACCOUNT_CONTRACT, Refusal, parse_window, read_universe, utc_text
from engine.load import load_strategy, read_market
from market import export, files, writers
from tests.engine.test_stream import DAY, END, MIN, START, market
from tests.helpers import refused
from tests.market.directory import directory, forged


STEP = 5 * MIN
SOURCE = '''
from nautilus_trader.model import BarType, DataType
from nautilus_trader.trading import Strategy


class Reader(Strategy):
    FOLLOW = "served"

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.seen = instrument_id, []

    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.iid}-1-MINUTE-LAST-EXTERNAL"))
        if self.FOLLOW == "every" or self.FOLLOW == "served" and not str(self.iid).startswith("CCCUSDT"):
            self.subscribe_data(DataType("PremiumIndex", metadata={"instrument_id": str(self.iid)}))

    def on_bar(self, bar):
        self.seen.append(("bar", bar.ts_init, str(bar.close)))

    def on_data(self, data):
        row = data.data
        self.seen.append((data.data_type.type_name, row.ts_init, row.ts_event, row.instrument_id, row.close))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


def closes(opens: np.ndarray) -> np.ndarray:
    """A close for each open, of either sign, all 8 decimals used."""
    return ((opens - START) // STEP % 7 - 3) * 12_345_679


def give(root: Path, symbols: list[str], opens: np.ndarray, months=(date(2026, 1, 1),), table="premium_index") -> None:
    """Write the `table` closes of `symbols` into an export tests.engine.test_stream.market made, counted in the receipt."""
    for symbol in symbols:
        path = root / symbol / "export.json"
        receipt = json.loads(path.read_text())
        piece = receipt["pieces"][0]
        piece["counts"][table] = writers.write_index_klines(root / symbol / piece["catalog_dir"], table, piece["instrument_id"], opens,
                                                            closes(opens), months)
        path.write_text(json.dumps(receipt))


class ReplayTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.symbols = market(self.root / "market")
        self.served = self.symbols[:2]

    def strategy(self, follow="served"):
        path = self.root / f"{follow}.py"
        path.write_text(SOURCE.replace('FOLLOW = "served"', f'FOLLOW = "{follow}"'))
        return load_strategy(path, "Reader", hashlib.sha256(path.read_bytes()).hexdigest())

    def replay(self, follow="served", start=START, trade_start=None, account=ACCOUNT_CONTRACT, index=()):
        window = parse_window(utc_text(start * 10**6), utc_text((trade_start or start) * 10**6), utc_text(END * 10**6))
        rows = read_market(self.root / "market", self.symbols, "c" * 32, START * 10**6, END * 10**6)
        finished, strategies, limitations = run.replay(rows, window, self.strategy(follow), read_universe(None, self.symbols),
                                                       self.root, account, tracks=index)
        finished.engine.dispose()
        return {name: strategy.seen for name, strategy in strategies.items()}, limitations

    def test_each_close_arrives_five_minutes_after_it_exactly_and_the_bars_are_as_without_it(self):
        plain, _ = self.replay("none")
        opens = np.arange(START, END - 2 * STEP, STEP)
        give(self.root / "market", self.served, opens)
        seen, _ = self.replay()
        for coin in ("AAA", "币安"):
            found = [event for event in seen[coin] if event[0] == "PremiumIndex"]
            self.assertEqual([(at, close, value) for _, at, close, _, value in found],
                             [((at + 2 * STEP) * 10**6, (at + STEP) * 10**6, Decimal(value).scaleb(-8))
                              for at, value in zip(opens.tolist(), closes(opens).tolist(), strict=True)])
            self.assertEqual({str(event[4].as_tuple().exponent) for event in found}, {"-8"})
            self.assertEqual([event[1] for event in seen[coin]], sorted(event[1] for event in seen[coin]))
        self.assertEqual({coin: [event for event in events if event[0] == "bar"] for coin, events in seen.items()}, plain)
        self.assertEqual(self.replay("none")[0], plain, "a source that does not follow it sees nothing of it")

    def test_a_close_at_the_start_lies_before_the_run_and_the_next_does_not(self):
        give(self.root / "market", self.served, np.arange(START, END - 2 * STEP, STEP))
        start = START + 6 * 3_600_000
        seen, _ = self.replay(start=start, trade_start=start)
        first = next(event for event in seen["AAA"] if event[0] == "PremiumIndex")
        self.assertEqual(first[1:3], ((start + 2 * STEP) * 10**6, (start + STEP) * 10**6))

    def test_a_subscription_without_the_series_and_a_month_not_imported_are_refused(self):
        give(self.root / "market", self.served, np.arange(START, END - 2 * STEP, STEP))
        caught = refused(self.replay, "every", account={**ACCOUNT_CONTRACT, "chunk_size": 1000}, error=Refusal)
        self.assertEqual(caught.code, "PREMIUM_INDEX_NOT_SERVED")
        self.assertIn("CCCUSDT-E1-PERP.BINANCE", str(caught))
        caught = refused(self.replay, index=("premium_index",), error=Refusal)
        self.assertEqual(caught.code, "PREMIUM_INDEX_MISSING")
        self.assertIn("CCCUSDT 2026-01", str(caught))

    def test_the_index_price_comes_beside_the_premium_index_after_it_and_each_is_refused_by_its_own_name(self):
        opens = np.arange(START, END - 2 * STEP, STEP)
        give(self.root / "market", self.served, opens, table="index_price")
        path = self.root / "both.py"
        path.write_text(SOURCE.replace("            self.subscribe_data(", """            self.subscribe_data(DataType("IndexPrice", metadata={"instrument_id": str(self.iid)}))
            self.subscribe_data("""))
        self.strategy = lambda follow: load_strategy(path, "Reader", hashlib.sha256(path.read_bytes()).hexdigest())
        caught = refused(self.replay, account={**ACCOUNT_CONTRACT, "chunk_size": 1000}, error=Refusal)
        self.assertEqual(caught.code, "PREMIUM_INDEX_NOT_SERVED")
        give(self.root / "market", self.served, opens)
        seen, _ = self.replay()
        due = [(at, kind) for kind, at, *_ in seen["AAA"] if kind != "bar"]
        self.assertEqual(due, [((at + 2 * STEP) * 10**6, kind) for at in opens.tolist() for kind in ("PremiumIndex", "IndexPrice")])
        caught = refused(self.replay, index=("index_price",), error=Refusal)
        self.assertEqual(caught.code, "INDEX_PRICE_MISSING")

    def test_a_day_without_rows_is_a_limitation_counted_by_the_opens_day(self):
        give(self.root / "market", self.served, np.arange(START, START + DAY, STEP))  # its last close is 00:00 of day 2
        give(self.root / "market", self.symbols[2:], np.empty(0, np.int64))
        _, limitations = self.replay(index=("premium_index",))
        self.assertEqual([text for text in limitations if "premium index" in text],
                         ["The market holds no usable premium index of these contracts on this many UTC days, and the source got none: "
                          "AAAUSDT 1 (2026-01-02); 币安USDT 1 (2026-01-02); CCCUSDT 2 (2026-01-01 to 2026-01-02)"])

    def test_the_months_needed_are_those_of_the_opens_delivered_in_the_window(self):
        native, february = "AAAUSDT-PERP.BINANCE", START + 31 * DAY
        writers.write_index_klines(self.root, "premium_index", native, np.empty(0, np.int64), np.empty(0, np.int64), [date(2026, 1, 1)])
        row = {"catalog_path": str(self.root), "instrument_id": native}
        missing = lambda low, high: load.months_missing(row, "PremiumIndex", low * 10**6, high * 10**6)  # noqa: E731
        self.assertEqual(missing(START, february + 2 * STEP), [], "1 February's first open is delivered at 00:10")
        self.assertEqual(missing(START, february + 2 * STEP + MIN), ["2026-02"])
        self.assertEqual(missing(february, february + DAY), ["2026-02"], "the month before the window is not needed")


class ExportTests(unittest.TestCase):
    def test_the_rows_of_the_window_are_exported_on_request_with_the_months_imported(self):
        """Only what is delivered before the end, from the first open at the start; a month without a file is not named."""
        profile = directory(self.addCleanup)
        opens = np.arange(START - DAY, START + DAY, STEP)
        for month, part in ((date(2025, 12, 1), opens[:288]), (date(2026, 1, 1), opens[288:])):
            forged(profile, "premium_index", month, "BTCUSDT",
                   {"symbol": ["BTCUSDT"] * len(part), "ts_open": part.tolist(), "close": closes(part).tolist()})
        end = START + 6 * 3_600_000
        found, values = export.index_rows(files.open_market(profile, "reader"), "2026-01-01", "premium_index", "BTCUSDT", START, end)
        self.assertEqual((found[0], found[-1]), (START, end - 3 * STEP))
        self.assertEqual(values.tolist(), closes(found).tolist())
        with tempfile.TemporaryDirectory() as temp:
            count = writers.write_index_klines(Path(temp), "premium_index", "BTCUSDT-PERP.BINANCE", found, values, [date(2026, 1, 1)])
            row = {"catalog_path": temp, "instrument_id": "BTCUSDT-PERP.BINANCE"}
            [path] = load.catalog_files(row, "PremiumIndex")
            self.assertEqual(load.file_bounds(path), ((START + 2 * STEP) * 10**6, (end - STEP) * 10**6))
            events = list(index_klines.events(index_klines.SERIES["premium_index"], None, [path]))
        self.assertEqual((count, [event.data.close for event in events]),
                         (len(found), [Decimal(value).scaleb(-8) for value in values.tolist()]))
