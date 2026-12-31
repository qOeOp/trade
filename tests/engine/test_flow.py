"""A kline's trades, quote volume and taker buys (engine.flow) in a replay: right after their kline, to on_data, and a
declared history's right after it, to on_historical_data; without --kline-flow, or with a row missing, a refusal."""
import hashlib
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
import shutil

import numpy as np
import pyarrow as pa
from nautilus_trader.persistence import ParquetDataCatalog

from engine import flow, run, strategy as strategy_runtime
from engine.config import Refusal, parse_window, read_universe, utc_text
from engine.load import klines_absent, load_strategy, read_market
from market import kline_flow, lifecycle, writers
from tests.engine.test_stream import DAY, DAYS, END, MIN, START, contract, quarters, series
from tests.helpers import refused

WATCHER = '''
from nautilus_trader.model import BarType, DataType
from nautilus_trader.trading import Strategy

FOLLOW = ("1-HOUR", "4-HOUR")


class FlowWatcher(Strategy):
    WARMUP = {"1-MINUTE": 0, "15-MINUTE": 0, "1-HOUR": 3, "4-HOUR": 0}

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.seen = instrument_id, []

    def on_start(self):
        for period in self.WARMUP:
            self.subscribe_bars(BarType.from_str(f"{self.iid}-{period}-LAST-EXTERNAL"))
        for period in FOLLOW:
            self.subscribe_data(DataType("BinanceBar", metadata={"bar_type": f"{self.iid}-{period}-LAST-EXTERNAL"}))

    def on_historical_bars(self, bars):
        self.seen.append(("bars", [bar.ts_event for bar in bars]))

    def on_historical_data(self, data):
        self.seen.append(("flows", [row.data.ts_event for row in data]))

    def on_bar(self, bar):
        self.seen.append(("bar", str(bar.bar_type), bar.ts_init, str(bar.close), str(bar.volume)))
        if bar.ts_init >= DROP and "4-HOUR" in str(bar.bar_type):
            self.unsubscribe_bars(bar.bar_type)

    def on_data(self, data):
        row = data.data
        self.seen.append(("flow", str(row.bar_type), row.ts_init, str(row.close), str(row.volume), row.count,
                          row.quote_volume, row.taker_buy_base_volume, row.taker_buy_quote_volume))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''
STEPS = {"15-MINUTE": 15, "1-HOUR": 60, "4-HOUR": 240}


def rows_of(bars) -> pa.Table:
    """kline_flow rows of `bars`: the taker buys a third of the volume, not on the size step."""
    count = len(bars["ts_open"])
    units = pa.array([Decimal("12.34567891")] * count)
    return pa.table({"symbol": ["x"] * count, "interval": ["x"] * count, "ts_open": bars["ts_open"],
                     "count": np.arange(count), "quote_volume": units,
                     "taker_buy_volume": bars["volume"] // 3, "taker_buy_quote_volume": units},
                    schema=kline_flow.schema.KLINE_FLOW.schema)


def export(root: Path, symbol: str, lacking=(), short=(), absent=()) -> None:
    """The contract's export with --kline-flow, its klines from a day before the window; `lacking` 1-hour rows left out,
    `short` {(period, open): the share of its volume a kline holds}, `absent` the (period, open) of klines not held."""
    every = np.arange(DAYS * 1440)
    contract(root, symbol, every, [START + 8 * 3_600_000], seed=1)
    iid, count = lifecycle.native_symbol(symbol, None), 0
    earlier = series(1, np.arange(-1440, DAYS * 1440))
    for period, minutes in STEPS.items():
        bars, kind = quarters(earlier, minutes), f"{iid}-{period}-LAST-EXTERNAL"
        for name, at in short:
            if name == period:
                bars["volume"][bars["ts_open"] == at] = bars["volume"][bars["ts_open"] == at] * short[name, at] // 1
        keep = np.array([(period, at) not in absent for at in bars["ts_open"].tolist()])
        bars = {name: values[keep] for name, values in bars.items()}
        if period != "15-MINUTE":  # contract wrote the window's
            writers.write_bars(ParquetDataCatalog(str(root / symbol)), kind, bars, minutes * MIN, 2, 3)
        rows = rows_of(bars)
        if period == "1-HOUR":
            rows = rows.filter(pa.array([at not in lacking for at in rows["ts_open"].to_pylist()]))
        count += writers.write_kline_flow(root / symbol, kind, bars, rows, minutes * MIN, 2, 3)
    path = root / symbol / "export.json"
    receipt = json.loads(path.read_text())
    receipt["pieces"][0]["counts"]["kline_flow"] = count
    path.write_text(json.dumps(receipt))


class FlowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def replay(self, symbols, *, source=WATCHER, drop=END, kline_flow=True, start=START):
        path = self.root / "watcher.py"
        path.write_text(source.replace("DROP", str(drop * 10**6)))
        loaded = load_strategy(path, "FlowWatcher", hashlib.sha256(path.read_bytes()).hexdigest())
        window = parse_window(utc_text(START * 10**6), utc_text(start * 10**6), utc_text(END * 10**6))
        rows = read_market(self.root / "market", symbols, "c" * 32, START * 10**6, END * 10**6)
        finished, strategies, self.limits = run.replay(rows, window, loaded, read_universe(None, symbols), self.root,
                                             tracks=("kline_flow",) if kline_flow else ())
        finished.engine.dispose()
        return {coin: strategy.seen for coin, strategy in strategies.items()}

    def test_each_kline_is_followed_by_its_trades_and_its_history_by_theirs(self):
        symbols = ["AAAUSDT", "币安USDT"]
        for symbol in symbols:
            export(self.root / "market", symbol)
        drop = START + DAY
        for seen in self.replay(symbols, drop=drop).values():
            hours = [(START - at * 60 * MIN - 1) * 10**6 for at in (2, 1, 0)]
            self.assertEqual(seen[:2], [("bars", hours), ("flows", hours)])
            of = {kind: [event for event in seen if event[0] == kind] for kind in ("bar", "flow")}
            for period, count in (("1-HOUR", DAYS * 24), ("4-HOUR", 6)):  # the drop comes on the seventh's bar
                rows = [event for event in of["flow"] if f"-{period}-" in event[1]]
                self.assertEqual(len(rows), count)
            self.assertEqual(sum("-4-HOUR-" in event[1] for event in of["bar"]), 7)
            self.assertFalse([event for event in of["flow"] if "MINUTE" in event[1]])  # not subscribed
            for index, event in enumerate(seen):
                if event[0] == "flow":
                    self.assertEqual(seen[index - 1][1:5], event[1:5])  # its own kline, just before it
                    self.assertEqual(event[7], Decimal(event[4]).quantize(Decimal("0.001")) / 3 // Decimal("0.001")
                                     * Decimal("0.001"))
                    self.assertEqual((event[6], event[8]), (Decimal("12.34567891"),) * 2)
            at = (START + 4 * 60 * MIN - 1) * 10**6
            self.assertEqual([(event[0], event[1].split("-")[-3][0]) for event in seen[2:] if event[2] == at],
                             [("bar", "M"), ("bar", "M"), ("bar", "H"), ("flow", "H"), ("bar", "H"), ("flow", "H")])

    def test_without_the_flag_reading_them_is_refused_and_not_reading_them_changes_nothing(self):
        contract(self.root / "market", "AAAUSDT", np.arange(DAYS * 1440), [START + 8 * 3_600_000], seed=1)
        bars = quarters(series(1, np.arange(-1440, DAYS * 1440)), 60)
        writers.write_bars(ParquetDataCatalog(str(self.root / "market" / "AAAUSDT")), "AAAUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL",
                           bars, 60 * MIN, 2, 3)
        plain = WATCHER.replace('"15-MINUTE": 0, ', "").replace(', "4-HOUR": 0', "")
        for source in (plain.replace('FOLLOW = ("1-HOUR", "4-HOUR")', "FOLLOW = ()"),
                       plain.replace("def on_historical_data", "def other").replace(', "4-HOUR")', ",)")):
            with self.subTest(source=source[180:330]):
                caught = refused(self.replay, ["AAAUSDT"], source=source, kline_flow=False, error=Refusal)
                self.assertEqual(caught.code, "KLINE_FLOW_NOT_SERVED")
        quiet = plain.replace("def on_historical_data", "def other").replace('FOLLOW = ("1-HOUR", "4-HOUR")', "FOLLOW = ()")
        [seen] = self.replay(["AAAUSDT"], source=quiet, kline_flow=False).values()
        self.assertEqual(sum(event[0] == "bar" and "HOUR" in event[1] for event in seen), DAYS * 24)
        caught = refused(self.replay, ["AAAUSDT"], source=quiet, error=Refusal)
        self.assertEqual(caught.code, "KLINE_FLOW_MISSING")  # asked for, and none exported

    def test_a_kline_without_its_row_comes_alone_and_is_listed_and_a_month_without_any_is_refused(self):
        hour, days = 60 * MIN, DAYS * 24
        for case, lacking, listed in (("before the history", (START - 5 * hour,), None),
                                      ("one of each month", (START - 2 * hour, START + 30 * hour),
                                       "AAAUSDT 1-HOUR 2025-12-31T22:00Z; AAAUSDT 1-HOUR 2026-01-02T06:00Z")):
            with self.subTest(case):
                shutil.rmtree(self.root / "market", ignore_errors=True)
                export(self.root / "market", "AAAUSDT", lacking=lacking)
                [seen] = self.replay(["AAAUSDT"]).values()
                gone = {(at + hour - 1) * 10**6 for at in lacking}
                hours = [(START - at * hour - 1) * 10**6 for at in (2, 1, 0)]
                self.assertEqual(seen[:2], [("bars", hours), ("flows", [at for at in hours if at not in gone])])
                self.assertEqual(sum("-1-HOUR-" in event[1] for event in seen if event[0] == "bar"), days)
                self.assertEqual(sum("-1-HOUR-" in event[1] for event in seen if event[0] == "flow"), days - (listed is not None))
                self.assertEqual([text.partition("(by open): ")[2] for text in self.limits if "taker buys" in text],
                                 [listed] if listed else [])
        with self.subTest("a warm-up of klines without rows, the month's later ones held"):
            shutil.rmtree(self.root / "market")
            export(self.root / "market", "AAAUSDT", lacking=range(START + 5 * hour, START + 8 * hour, hour))
            [seen] = self.replay(["AAAUSDT"], start=START + 8 * hour).values()
            self.assertEqual([event[0] for event in seen[:2]], ["bars", "bar"])
            self.assertIn("3 klines reached the source", str(self.limits))
        for month, lacking in (("2025-12", range(START - 3 * hour, START, hour)), ("2026-01", range(START, END, hour)),
                               ("2026-01", range(START + 30 * hour, END, hour))):
            with self.subTest(month, lacking=lacking):
                shutil.rmtree(self.root / "market")
                export(self.root / "market", "AAAUSDT", lacking=lacking)
                caught = refused(self.replay, ["AAAUSDT"], error=Refusal)
                self.assertEqual(caught.code, "KLINE_FLOW_MISSING")
                self.assertIn(f"AAAUSDT 1-HOUR {month}", str(caught))

    def test_a_kline_holding_less_volume_than_its_minutes_is_listed_and_the_run_goes_on(self):
        """#6231: its bar and its taker buys reach the source as given; within 1% it is not listed; the history,
        older than the export's minutes, is counted as not compared."""
        hour = 60 * MIN
        export(self.root / "market", "AAAUSDT", short={
            ("1-HOUR", START - 5 * hour): 0.5, ("1-HOUR", START - 2 * hour): 0.25, ("1-HOUR", START + 30 * hour): 0.6,
            ("1-HOUR", START + 31 * hour): 0.995, ("4-HOUR", START + 4 * hour): 0.9})
        for given in (True, False):
            with self.subTest(kline_flow=given):
                source = WATCHER if given else WATCHER.replace("for period in FOLLOW", "for period in ()").replace(
                    "def on_historical_data", "def other")
                [seen] = self.replay(["AAAUSDT"], source=source, kline_flow=given).values()
                self.assertEqual(sum("-1-HOUR-" in event[1] for event in seen if event[0] == "bar"), DAYS * 24)
                [limit] = [text for text in self.limits if "less volume" in text]
                self.assertTrue(limit.startswith("2 klines hold over 1% less volume than their own minutes"), limit)
                self.assertEqual(limit.partition("volume held: ")[2], "AAAUSDT 1-HOUR 2026-01-02T06:00Z 60.0%; AAAUSDT 4-HOUR 2026-01-01T04:00Z 90.0%")
                self.assertEqual([text[:42] for text in self.limits if "not compared" in text], ["The volume of 3 klines from before --start"])

    def test_declared_klines_a_contract_lacks_while_its_minutes_are_held_are_listed_and_the_run_goes_on(self):
        """#6747: a period the contract holds none of, and one that ends early; the contract that holds all is not named."""
        hour, days = 60 * MIN, range(START - DAY, END, 4 * 60 * MIN)
        for case, absent, listed in (
                ("nothing", (), []),
                ("a period another contract holds", {("4-HOUR", at) for at in days},
                 ["1 of 2 contracts lack", f"({DAYS} contract days)", f"BBBUSDT 4-HOUR {DAYS} (2026-01-01 to 2026-01-0{DAYS})"]),
                ("the last day", {("1-HOUR", at) for at in range(END - DAY, END, hour)},
                 ["1 of 2 contracts lack", "(1 contract days)", f"BBBUSDT 1-HOUR 1 (2026-01-0{DAYS})"]),
                ("the history before a start, which then comes later", {("1-HOUR", START + 6 * hour)},
                 ["1 of 2 contracts lack", "(1 contract days)", "BBBUSDT 1-HOUR 1 (2026-01-01)"]),
                ("before the history", {("1-HOUR", START - 8 * hour)}, [])):
            with self.subTest(case):
                shutil.rmtree(self.root / "market", ignore_errors=True)
                export(self.root / "market", "AAAUSDT")
                export(self.root / "market", "BBBUSDT", absent=absent)
                seen = self.replay(["AAAUSDT", "BBBUSDT"], start=START + 8 * hour)
                self.assertEqual(len(seen), 2)
                texts = [text for text in self.limits if "lack klines" in text]
                self.assertEqual(len(texts), bool(listed), self.limits)
                for part in listed:
                    self.assertIn(part, texts[0])
                self.assertNotIn("AAAUSDT", "".join(texts))
        with self.subTest("a contract closed before the trading start gets no source"):
            shutil.rmtree(self.root / "market")
            for symbol in ("AAAUSDT", "BBBUSDT"):
                export(self.root / "market", symbol, absent={("1-HOUR", START + 6 * hour)})
            rows = read_market(self.root / "market", ["AAAUSDT", "BBBUSDT"], "c" * 32, START * 10**6, END * 10**6)
            rows[0]["episode"] = {"start_ns": 0, "events": [{"type": "InstrumentClose", "ts_event": (START + 7 * hour) * 10**6}]}
            [text] = klines_absent(rows, (("1-HOUR", 3),), parse_window(*(utc_text(at * 10**6) for at in (START, START + 8 * hour, END))))
            self.assertIn("1 of 1 contracts lack", text)
            self.assertNotIn("AAAUSDT", text)

    def test_the_first_kline_of_a_contract_listed_in_the_window_is_not_counted_as_before_it(self):
        contract(self.root / "market", "AAAUSDT", np.arange(100, DAYS * 1440), [START + 8 * 3_600_000], seed=1)
        bars = quarters(series(1, np.arange(100, DAYS * 1440)), 60)
        writers.write_bars(ParquetDataCatalog(str(self.root / "market" / "AAAUSDT")), "AAAUSDT-PERP.BINANCE-1-HOUR-LAST-EXTERNAL",
                           bars, 60 * MIN, 2, 3)
        self.replay(["AAAUSDT"], source=WATCHER.replace("for period in FOLLOW", "for period in ()").replace(
            "def on_historical_data", "def other").replace(', "4-HOUR": 0', ""), kline_flow=False)
        self.assertEqual([text for text in self.limits if "volume" in text], [])

    def test_a_subscription_names_a_longer_kline_the_source_has(self):
        export(self.root / "market", "AAAUSDT")
        for period in ("1-MINUTE", "2-HOUR"):
            caught = refused(self.replay, ["AAAUSDT"], source=WATCHER.replace('FOLLOW = ("1-HOUR"', f'FOLLOW = ("{period}"'),
                             error=Refusal)
            self.assertEqual(caught.code, strategy_runtime.OUTSIDE)
        self.assertIn(flow.KIND, str(caught))


if __name__ == "__main__":
    unittest.main()
