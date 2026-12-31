"""Open interest and long/short ratio imports into throwaway market directories, and the coverage and exports
that read them. No active market or real network."""

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow.compute as pc

from cli import main
from market import coverage, files, metrics, sources
from tests.market.directory import directory, read, seed, seed_klines
from tests.market.exchange import Exchange, day_ms, serving, zipped
from shared import clock
from shared.refusals import refuse
from tests.helpers import refused


JAN = date(2025, 1, 1)
START = day_ms(JAN)
HEADER = ",".join(metrics.COLUMNS) + "\n"
LACKING = ("The market holds no usable open interest or long/short ratios of these contracts on this many UTC days, and the "
           "source got none: ")


def stamp(at: int) -> str:
    return datetime.fromtimestamp(at / 1000, UTC).strftime("%Y-%m-%d %H:%M:%S")


def line(at: int, oi="1000.5000000000000000", ratios=("1.25", "2.50000000", "0.75"), symbol="BTCUSDT") -> str:
    return f"{stamp(at)},{symbol},{oi},123.45,{ratios[0]},{ratios[1]},{ratios[2]},0.9\n"


def day_text(day: date, symbol="BTCUSDT", skip=()) -> str:
    low = day_ms(day)
    # The archive's rows are not in time order.
    return HEADER + "".join(line(at, oi=f"{1000 + (at - low) // metrics.STEP}.5", symbol=symbol)
                            for at in reversed(range(low, low + sources.DAY, metrics.STEP)) if at not in skip)


def put(exchange: Exchange, day: date, text: str, symbol="BTCUSDT") -> None:
    key = sources.metrics_key(symbol, day.isoformat())
    exchange.put(key, zipped(Path(key).name.removesuffix(".zip") + ".csv", text))


def path_of(root: Path, text: str) -> Path:
    path = Path(root) / "day.zip"
    path.write_bytes(zipped("day.csv", text))
    return path


class ParseTests(unittest.TestCase):
    def test_exact_keeps_every_decimal_and_refuses_what_the_column_cannot_hold(self):
        self.assertEqual(metrics.exact("95916.9940000000000000", "oi"), "95916.9940000000000000")
        self.assertEqual(metrics.exact("0.0000000000000001", "ratio"), "0.0000000000000001")
        self.assertEqual(metrics.exact("0", "ratio"), "0")
        self.assertEqual(metrics.exact("9" * 22 + ".5", "oi"), "9" * 22 + ".5")
        for text in ("0.00000000000000001", "1" + "0" * 22, "1E+1000000000", "1E-1000000000"):
            with self.subTest(text=text):
                caught = refused(metrics.exact, text, "oi")
            self.assertEqual(caught.code, "SCALE_LOSS")
        # Only a ratio is rounded, and only its decimals: 17 in some archives until mid-2023.
        self.assertEqual([metrics.ratio(text, "ratio") for text in ("0.49776046738072055", "0.4977604673807", "9" * 21 + ".99999999999999994")],
                         ["0.4977604673807206", "0.4977604673807", "9" * 21 + ".9999999999999999"])
        for text in ("1" + "0" * 22, "1E+1000000000", "1E-1000000000"):
            self.assertEqual(refused(metrics.ratio, text, "ratio").code, "SCALE_LOSS")
        for text in ("-1", "NaN", "Infinity", "oops"):
            self.assertEqual(refused(metrics.ratio, text, "ratio").code, "SOURCE_SHAPE")
        for text in ("-1", "NaN", "Infinity", "oops"):
            with self.subTest(text=text):
                caught = refused(metrics.exact, text, "oi")
            self.assertEqual(caught.code, "SOURCE_SHAPE")

    def test_rows_come_in_time_order_with_identical_repeats_merged_and_empty_ratios_kept_empty(self):
        a, b = START, START + metrics.STEP
        text = HEADER + line(b, ratios=("", "2.5", "")) + line(a) + line(a) + line(b, ratios=("", "2.5", ""))
        with tempfile.TemporaryDirectory() as temp:
            found, readings = metrics.rows(path_of(temp, text), "BTCUSDT", "2025-01-01")
        self.assertEqual(found, [("BTCUSDT", a, "1000.5000000000000000", "1.25", "2.50000000", "0.75"),
                                 ("BTCUSDT", b, "1000.5000000000000000", None, "2.5", None)])
        self.assertEqual(readings, {"rows": 2, "repeated_rows": 2, "dropped_rows": 0,
                                    "empty": {"count_toptrader_long_short_ratio": 1, "sum_toptrader_long_short_ratio": 0,
                                              "count_long_short_ratio": 1}})

    def test_a_bad_row_is_dropped_alone_and_a_file_that_is_not_the_contracts_metrics_is_refused(self):
        good, bad = START + metrics.STEP, {
            "off the grid": line(START + 2_000), "the next day's midnight": line(START + sources.DAY),
            "no open interest": line(START, oi=""), "open interest 0, which REST does not give": line(START, oi="0E-16"),
            "a negative ratio": line(START, ratios=("-1", "1", "1")), "too large": line(START, oi="1" + "0" * 22),
            "a zoned time": line(START).replace("00:00:00", "00:00:00Z"),
            "two rows differ": line(START) + line(START, oi="1") + line(START)}
        broken = {"another contract": line(START, symbol="ETHUSDT"), "a short row": "2025-01-01 00:00:00,BTCUSDT,1\n"}
        with tempfile.TemporaryDirectory() as temp:
            for name, text in bad.items():
                with self.subTest(name):
                    found, readings = metrics.rows(path_of(temp, HEADER + text + line(good)), "BTCUSDT", "2025-01-01")
                    self.assertEqual(([row[1] for row in found], readings["rows"] + readings["dropped_rows"] + readings["repeated_rows"]),
                                     ([good], text.count("\n") + 1))
            texts = {**{name: HEADER + text + line(good) for name, text in broken.items()},
                     "another header": HEADER.replace("create_time", "time") + line(good)}
            for name, text in texts.items():
                with self.subTest(name):
                    self.assertEqual(refused(metrics.rows, path_of(temp, text), "BTCUSDT", "2025-01-01").code, "SOURCE_SHAPE")


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="metrics-test-")
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)

    def market(self):
        profile = directory(self.addCleanup)
        # The eve and first day of the month: data_tests checks a member traded on its eve.
        times = START - sources.DAY + np.arange(2880, dtype=np.int64) * 60_000
        price = np.full(2880, 100 * 10**8, dtype=np.int64)
        columns = {"ts_open": times, **{name: price for name in ("open", "high", "low", "close")},
                   "volume": np.full(2880, 10000, dtype=np.int64)}
        seed(profile, month="2025-01", through="2025-02-01",
             terms=[("BTCUSDT", {"price_increment": "0.01", "size_increment": "0.001"})],
             bars={("BTCUSDT", "LAST"): columns, ("BTCUSDT", "MARK"): {**columns, "volume": np.zeros(2880, np.int64)}},
             funding={"BTCUSDT": [(START - sources.DAY + 8 * 3_600_000 * i, Decimal("0.0001")) for i in range(6)]},
             members=[(JAN, "BTCUSDT")])
        return profile

    @staticmethod
    def raising(code: str):
        raise refuse(code, "refused")

    def exchange(self, days, symbol="BTCUSDT", **kw) -> Exchange:
        exchange = Exchange(START)
        for day in days:
            put(exchange, day, day_text(day, symbol, **kw), symbol)
        return exchange

    def test_month_stored_exactly_as_one_file_with_coverage_through_the_cli(self):
        profile = self.market()
        named = self.cache / "market.json"
        named.write_text(json.dumps({"name": "metrics", "holds": "market", "kind": "isolated", "root": profile["root"]}))
        days = [date(2025, 1, n) for n in range(1, 32)]
        skip = {START + 7 * metrics.STEP}
        with serving(self.exchange(days, skip=skip)), patch("sys.stdout", new_callable=io.StringIO) as out, \
                patch("sys.stderr", new_callable=io.StringIO):
            rc = main.main(["market", "import-metrics", "--market", str(named), "--month", "2025-01",
                            "--cache-root", str(self.cache)])
        result = json.loads(out.getvalue())
        self.assertEqual(rc, 0, result)
        imported = result["per_symbol"]["BTCUSDT"]  # the month's universe members: BTCUSDT only
        self.assertEqual((list(result["per_symbol"]), imported["from"], imported["through"]),
                         (["BTCUSDT"], "2025-01-01", "2025-02-01"))
        self.assertEqual(result["rows"], 31 * 288 - 1)
        self.assertEqual(imported["readings"]["2025-01-01"]["rows"], 287)
        self.assertEqual(imported["unpublished"], [])
        first = tuple(read(profile, "metrics").slice(0, 1).to_pylist()[0].values())
        self.assertEqual(first, ("BTCUSDT", START, Decimal("1000.5"), Decimal("1.25"), Decimal("2.5"), Decimal("0.75")))
        self.assertEqual(read(profile, "metrics", market_day=JAN.isoformat()).num_rows, 287)  # the first day alone
        market = files.open_market(profile, "reader")
        facts = coverage.metrics_facts(market, date(2025, 1, 31).isoformat(), ["BTCUSDT"], START,
                                       day_ms(date(2025, 2, 1)) + sources.DAY)["BTCUSDT"]
        part, = facts["months"]
        self.assertEqual((part["rows"], part["missing_rows"], part["empty"]["count_long_short_ratio"]),
                         (31 * 288 - 1, 1, 0))
        self.assertEqual((facts["first_ms"], facts["uncovered_intervals_ms"]),
                         (START, [[day_ms(date(2025, 2, 1)), day_ms(date(2025, 2, 1)) + sources.DAY]]))
        with serving(self.exchange(days)):
            caught = refused(metrics.import_month, profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)
        self.assertEqual(caught.code, "MONTH_EXISTS")

    def test_export_gives_the_rows_visible_in_the_window_by_the_rule_only_on_request(self):
        import pyarrow.parquet as parquet
        from market import export, writers
        from engine import load, run
        from engine.config import METRICS_RHYTHMS
        profile = self.market()
        with serving(self.exchange([JAN])):
            metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)
        low, high = START * 10**6, (START + sources.DAY) * 10**6
        found = export.export_catalogs(profile, None, ["BTCUSDT"], low, high, fresh=True, root=self.cache, workers=1,
                                       tracks=("metrics",))
        receipt = found["receipts"]["BTCUSDT"]
        # In the window: create_time at or after 00:00 and the visibility (create_time + 10 min) before 24:00.
        self.assertEqual((receipt["metrics_rule"], receipt["pieces"][0]["counts"]["metrics"]),
                         (writers.METRICS_RULE, 286))
        path, = (Path(found["root"]) / "BTCUSDT" / "data" / "metrics").rglob("*.parquet")
        table = parquet.read_table(path)
        self.assertEqual(table.schema.metadata[b"rule"].decode(), writers.METRICS_RULE)
        self.assertEqual(table.column("ts_init").to_pylist()[:2], [low + 10 * 60 * 10**9, low + 15 * 60 * 10**9])
        self.assertEqual(table.column("ts_event").to_pylist()[-1], high - 15 * 60 * 10**9)
        market = files.open_market(profile, "reader")
        kept = export.metrics_rows(market, "2025-01-31", "BTCUSDT", START, None, START + sources.DAY)
        with files.lock(market := files.open_market(profile, "import")):  # one row with an open interest of 0, as archives hold
            rows = [("BTCUSDT", *(row if index else (row[0], Decimal(0), *row[2:]))) for index, row in enumerate(kept)]
            files.place(market, [files.write_file(market, "metrics", JAN, "BTCUSDT", [metrics.batch(rows)])])
        self.assertEqual(export.metrics_rows(files.open_market(profile, "reader"), "2025-01-31", "BTCUSDT", START, None, START + sources.DAY), kept[1:])
        row = {"catalog_path": str(Path(found["root"]) / "BTCUSDT"),
               "instrument_id": run.InstrumentId.from_str(receipt["pieces"][0]["instrument_id"])}
        first = next(run.metrics_events(row, METRICS_RHYTHMS["5-MINUTE"], high))
        # Stored 1.25, 2.5 and 0.75, shown as REST shows them: account ratios from 4-decimal shares (5556 / 4444,
        # 4286 / 5714), the position ratio to 4 decimals.
        self.assertEqual(first.data, run.strategy_runtime.Metrics(row["instrument_id"], Decimal("1000.5"), Decimal("1.2502"),
                                                 Decimal("2.5"), Decimal("0.7501"), low,
                                                 low + 10 * 60 * 10**9))
        self.assertEqual(load.months_missing(row, "Metrics", low, high), [])
        noon = low + sources.DAY * 10**6 // 2
        later = export.export_catalogs(profile, None, ["BTCUSDT"], noon, high, fresh=True, root=self.cache, workers=1,
                                       tracks=("metrics",))
        path, = (Path(later["root"]) / "BTCUSDT" / "data" / "metrics").rglob("*.parquet")
        self.assertEqual(parquet.read_table(path).column("ts_event").to_pylist()[0], noon)
        self.assertEqual(later["receipts"]["BTCUSDT"]["pieces"][0]["counts"]["metrics"], 142)
        plain = export.export_catalogs(profile, None, ["BTCUSDT"], low, high, fresh=True, root=self.cache, workers=1)
        self.assertNotIn("metrics", plain["receipts"]["BTCUSDT"]["pieces"][0]["counts"])
        self.assertNotIn("metrics_rule", plain["receipts"]["BTCUSDT"])
        self.assertFalse(list(Path(plain["root"]).rglob("metrics")))

    def pool(self) -> tuple[dict, Exchange]:
        """January's members BTCUSDT, ETHUSDT and SOLUSDT, February's BTCUSDT; Binance published January's metrics of BTCUSDT
        but the 10th, none of ETHUSDT and, of SOLUSDT, one archive that is not metrics."""
        profile = self.market()
        seed(profile, month="2025-02", through="2025-02-02", terms=[], bars={}, members=[(JAN, symbol) for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT")]
             + [(date(2025, 2, 1), "BTCUSDT")])
        exchange = Exchange(START)
        for day in clock.month_days(JAN):
            if day != date(2025, 1, 10):
                put(exchange, day, day_text(day))
        put(exchange, JAN, day_text(JAN, "SOLUSDT").replace("create_time", "time"), "SOLUSDT")
        return profile, exchange

    def backfill(self, profile, exchange, unpublished, skipped, first=JAN, superseded=lambda: False) -> dict:
        entry = {"rows": 0}
        members = {JAN: ["BTCUSDT", "ETHUSDT", "SOLUSDT"], date(2025, 2, 1): ["BTCUSDT"]}
        failed = lambda exc: "retry" if exc.code == "SOURCE_UNREACHABLE" else "contract"  # noqa: E731
        with serving(exchange):
            metrics.backfill(profile, metrics.due(files.open_market(profile, "reader"), members, first), first, date(2025, 2, 20), self.cache, unpublished, skipped, lambda _: None, entry, failed,
                             superseded)
        return entry

    def test_the_pools_history_fills_and_records_a_month_binance_never_published(self):
        profile, exchange = self.pool()
        unpublished, skipped = set(), {}
        self.assertEqual(self.backfill(profile, exchange, unpublished, skipped), {"rows": 30 * 288, "left": 0})
        stored = metrics.stored_days(files.open_market(profile, "reader"))
        self.assertEqual(stored, {"BTCUSDT": {JAN: set(clock.month_days(JAN)) - {date(2025, 1, 10)}}, "ETHUSDT": {JAN: set()}, "SOLUSDT": {JAN: set()}})
        self.assertEqual(skipped, {})
        self.assertEqual([path for path in self.cache.rglob("*.zip*")], [])
        with patch.object(sources, "published", side_effect=AssertionError("asked again")):
            self.assertEqual(self.backfill(profile, exchange, unpublished, skipped), {"rows": 0, "left": 0})
        # After a restart the holes are asked for once more: what Binance published since goes in, over the file without rows.
        self.assertEqual(self.backfill(profile, exchange, set(), {}), {"rows": 0, "left": 0})
        put(exchange, date(2025, 1, 5), day_text(date(2025, 1, 5), "ETHUSDT"), "ETHUSDT")
        self.assertEqual(self.backfill(profile, exchange, set(), skipped), {"rows": 288, "left": 0})
        self.assertEqual(metrics.held_days(files.open_market(profile, "reader"), "ETHUSDT"), {date(2025, 1, 5)})

    def test_a_contract_is_due_from_its_first_traded_day_before_it_is_a_member(self):
        """#6576: a replay trades a contract from its listing on. NEWUSDT listed on January 20 and HOLEUSDT, without an archive,
        on the 25th; Binance goes on giving klines of GONEUSDT, delisted, without volume."""
        profile, exchange = self.pool()
        january = clock.month_days(JAN)
        for symbol, days, volume in (("NEWUSDT", january[19:], 1), ("HOLEUSDT", january[24:], 1), ("GONEUSDT", january, 0)):
            seed_klines(profile, symbol, days, volume)
        seed_klines(profile, "NEWUSDT", january[:19], 0)
        for day in january:  # archives of days nobody trades on are never asked for
            put(exchange, day, day_text(day, "NEWUSDT"), "NEWUSDT")
            put(exchange, day, day_text(day, "GONEUSDT"), "GONEUSDT")
        market = files.open_market(profile, "reader")
        found = metrics.due(market, {JAN: ["BTCUSDT"]}, JAN)
        self.assertEqual(found, {JAN: {"BTCUSDT": JAN, "NEWUSDT": january[19], "HOLEUSDT": january[24]}})
        asked, original = set(), sources.published
        with patch.object(sources, "published", side_effect=lambda cache, key: asked.add(key) or original(cache, key)):
            unpublished: set = set()
            self.assertEqual(self.backfill(profile, exchange, unpublished, {}), {"rows": 42 * 288, "left": 0})
            stored = metrics.stored_days(market)
            self.assertEqual((stored["NEWUSDT"], stored["HOLEUSDT"], "GONEUSDT" in stored), ({JAN: set(january[19:])}, {JAN: set()}, False))
            self.assertEqual({key for key in asked if "GONE" in key or "NEWUSDT" in key},
                             {sources.metrics_key("NEWUSDT", day.isoformat()) for day in january[19:]})
            # After a restart only what is missing from the first traded day on is asked for again.
            asked.clear()
            self.assertEqual(self.backfill(profile, exchange, set(), {}), {"rows": 0, "left": 0})
            self.assertEqual({key for key in asked if "NEW" in key or "HOLE" in key},
                             {sources.metrics_key("HOLEUSDT", day.isoformat()) for day in january[24:]})

    def test_an_import_takes_every_contract_due_and_starts_a_new_one_at_its_first_traded_day(self):
        profile, exchange = self.pool()
        january = clock.month_days(JAN)
        for symbol in ("NEWUSDT", "HOLEUSDT"):
            seed_klines(profile, symbol, january[24:])
        for day in january[24:]:
            put(exchange, day, day_text(day, "NEWUSDT"), "NEWUSDT")
        with serving(exchange):  # from a day after its first traded one, a month without archives is not recorded
            metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)
            self.assertEqual(refused(metrics.import_month, profile, JAN, self.cache, ["HOLEUSDT"], log=lambda _: None, first=january[25]).code,
                             "ARCHIVE_NOT_PUBLISHED")
            found = metrics.import_month(profile, JAN, self.cache, ["NEWUSDT", "HOLEUSDT"], log=lambda _: None)["per_symbol"]
            self.assertEqual({symbol: (entry["from"], entry["rows"]) for symbol, entry in found.items()},
                             {"NEWUSDT": ("2025-01-25", 7 * 288), "HOLEUSDT": ("2025-01-25", 0)})
            self.assertEqual(refused(metrics.import_month, profile, JAN, self.cache, ["NEWUSDT"], log=lambda _: None).code, "MONTH_EXISTS")
        # A whole contract keeps none of the others from an import that names none.
        profile = self.market()
        seed_klines(profile, "NEWUSDT", january[24:])
        for day in january:
            put(exchange, day, day_text(day))
        every = lambda *symbols: metrics.import_month(profile, JAN, self.cache, list(symbols) or None, log=lambda _: None)  # noqa: E731
        with serving(exchange):
            every("BTCUSDT")
            self.assertEqual({symbol: entry["rows"] for symbol, entry in every()["per_symbol"].items()}, {"NEWUSDT": 7 * 288})
            self.assertEqual(refused(every).code, "MONTH_EXISTS")
            # Nor from one that names several (#6605 D6).
            shutil.rmtree(Path(profile["root"]) / "metrics")
            every("BTCUSDT")
            self.assertEqual({symbol: entry["rows"] for symbol, entry in every("BTCUSDT", "NEWUSDT")["per_symbol"].items()},
                             {"NEWUSDT": 7 * 288})
            self.assertEqual(refused(every, "BTCUSDT", "NEWUSDT").code, "MONTH_EXISTS")

    def test_an_absent_month_stays_not_imported_unless_binance_published_others_of_it(self):
        profile, _ = self.pool()
        unpublished = set()
        self.assertEqual((self.backfill(profile, Exchange(START), unpublished, {}), unpublished), ({"rows": 0, "left": 3}, set()))
        self.assertEqual(files.entries(files.open_market(profile, "reader"), "metrics"), [])
        # Nor does a manual import record one for a contract that was no member, or from a day within the month.
        profile, exchange = self.pool()
        with serving(exchange):
            metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)
            for symbol, first in (("XRPUSDT", None), ("ETHUSDT", date(2025, 1, 2))):
                self.assertEqual(refused(metrics.import_month, profile, JAN, self.cache, [symbol], log=lambda _: None, first=first).code,
                                 "ARCHIVE_NOT_PUBLISHED")

    def test_a_contract_without_a_usable_archive_keeps_no_later_one_from_an_import_of_all_members(self):
        profile, _ = self.pool()
        exchange = self.exchange(clock.month_days(JAN), "SOLUSDT")
        with serving(exchange):
            found = metrics.import_month(profile, JAN, self.cache, None, log=lambda _: None)["per_symbol"]
        self.assertEqual({symbol: entry["rows"] for symbol, entry in found.items()}, {"SOLUSDT": 31 * 288, "BTCUSDT": 0, "ETHUSDT": 0})

    def test_the_history_leaves_the_rest_when_time_range_or_source_ends(self):
        profile, exchange = self.pool()
        self.assertEqual(self.backfill(profile, exchange, set(), {}, superseded=lambda: True), {"rows": 0, "left": 3})
        with patch.object(metrics, "SECONDS", -1):
            self.assertEqual(self.backfill(profile, exchange, set(), {}), {"rows": 0, "left": 3})
        unpublished, skipped = set(), {}
        down = refuse("SOURCE_UNREACHABLE", "down")
        with patch.object(sources, "published", side_effect=down) as asked, patch.object(metrics, "WORKERS", 1):
            self.assertEqual(self.backfill(profile, exchange, unpublished, skipped), {"rows": 0, "left": 3})
        self.assertEqual((asked.call_count, unpublished, skipped), (1, set(), {}))
        self.assertEqual(self.backfill(profile, exchange, set(), {}, first=date(2025, 1, 30)), {"rows": 576, "left": 0})
        self.assertEqual(self.backfill(profile, exchange, set(), {}, first=date(2025, 2, 1)), {"rows": 0, "left": 0})

    def test_a_month_without_archives_is_exported_as_such_and_an_unimported_one_is_not(self):
        from engine import load, run
        from market import export
        profile, exchange = self.pool()
        low, high = START * 10**6, (START + sources.DAY) * 10**6
        found = lambda: export.export_catalogs(profile, None, ["BTCUSDT"], low, high, root=self.cache / "exports", workers=1,  # noqa: E731
                                               tracks=("metrics",))
        row = lambda receipt: {"symbol": "BTCUSDT", "episode": None, "catalog_path": str(Path(receipt["root"]) / "BTCUSDT"),  # noqa: E731
                               "instrument_id": run.InstrumentId.from_str(receipt["receipts"]["BTCUSDT"]["pieces"][0]["instrument_id"])}
        before = row(found())
        self.assertEqual((load.months_missing(before, "Metrics", low, high), load.rows_absent([(before, low)], high, "Metrics", "open interest or long/short ratios")),
                         (["2025-01"], [LACKING + "BTCUSDT 1 (2025-01-01)"]))
        market = files.open_market(profile, "import")
        with files.lock(market):
            files.place(market, [files.write_file(market, "metrics", JAN, "BTCUSDT", [])])
        after = row(found())  # not the cached export
        self.assertEqual((load.months_missing(after, "Metrics", low, high), load.rows_absent([(after, low)], high, "Metrics", "open interest or long/short ratios")),
                         ([], [LACKING + "BTCUSDT 1 (2025-01-01)"]))
        self.assertEqual(files.latest_day(files.open_market(profile, "reader")), files.last_day(files.open_market(profile, "reader"), "bar"))
        facts = coverage.metrics_facts(files.open_market(profile, "reader"), "2025-01-31", ["BTCUSDT"], START, START + sources.DAY)["BTCUSDT"]
        self.assertEqual((facts["months"][0]["rows"], len(facts["months"][0]["missing_days"])), (0, 31))

    def test_coverage_lists_the_market_as_often_for_many_months_as_for_one(self):
        """Each month held listed every month's folder again: 9 of 23 s for three contracts over five years."""
        profile = self.market()
        market, months = files.open_market(profile, "import"), [date(2024, 11, 1), date(2024, 12, 1), JAN]
        with files.lock(market):
            files.place(market, [files.write_file(market, "metrics", month, "BTCUSDT", []) for month in months])
        later = Path(profile["root"]) / "metrics" / "2025-02" / "BTCUSDT.parquet"  # past the window and the market day: not read
        later.parent.mkdir()
        later.write_bytes(b"unreadable")
        reader, listed = files.open_market(profile, "reader"), []
        for low, high in ((JAN, date(2025, 2, 1)), (months[0], date(2025, 2, 1)), (months[0], date(9999, 12, 31))):
            with patch.object(files, "entries", side_effect=files.entries) as entries:
                facts = coverage.metrics_facts(reader, "2025-01-31", ["BTCUSDT"], day_ms(low), day_ms(high))["BTCUSDT"]
            listed.append((len(facts["months"]), entries.call_count))
        self.assertEqual(listed, [(1, listed[0][1]), (3, listed[0][1]), (3, listed[0][1])])

    def test_the_market_digest_asks_no_contract_file_for_its_time_and_changes_with_each_one_placed(self):
        profile = self.market()
        market, seen = files.open_market(profile, "import"), []

        def digest() -> str:
            asked, stat = [], Path.stat
            with patch.object(Path, "stat", autospec=True, side_effect=lambda path, **given: (asked.append(path), stat(path, **given))[1]):
                found = files.files_digest(files.open_market(profile, "reader"))
            self.assertFalse([path for path in asked if path.parent.parent.name == "metrics"])
            return found

        for symbol in ("BTCUSDT", "ETHUSDT", "BTCUSDT"):  # a new month, a new file in it, a file replaced
            seen.append(digest())
            self.assertEqual(digest(), seen[-1])
            with files.lock(market):
                files.place(market, [files.write_file(market, "metrics", JAN, symbol, [])])
        self.assertEqual(len({*seen, digest()}), 4)

    def test_a_replay_needs_no_metrics_of_a_month_its_contract_did_not_trade_in(self):
        """#6601. GONEUSDT last trades on January 30, less than 7 days before the market day February 2: no halt is derived, and
        its February minutes have no volume. A month the market cannot show to be such a one stays refused."""
        from types import SimpleNamespace
        from engine import load, run, warmup
        from engine.config import Refusal, parse_window, utc_text
        from market import export
        february, end = date(2025, 2, 1), day_ms(date(2025, 2, 3))
        opens = list(range(day_ms(date(2025, 1, 30)), end, 60_000))

        def plan(track="metrics", volumes=None, without=None, members=(JAN,), window=(opens[0], end)):
            """The limitations of a replay of `window`; `volumes` by open time, one minute missing."""
            profile, kept = directory(self.addCleanup), [at for at in opens if at != without]
            volume = [(volumes or {}).get(at, 10**8 if at < day_ms(date(2025, 1, 31)) else 0) for at in kept]
            bars = {("GONEUSDT", kind): {"ts_open": kept, **{name: [100 * 10**8] * len(kept) for name in ("open", "high", "low", "close")},
                                         "volume": volume if kind == "LAST" else [0] * len(kept)} for kind in ("LAST", "MARK")}
            day = seed(profile, month="2025-02", through="2025-02-03", bars=bars, members=[(month, "GONEUSDT") for month in members],
                       terms=[("GONEUSDT", {"price_increment": "0.01", "size_increment": "0.001"})],
                       funding={"GONEUSDT": [(day_ms(month), Decimal("0.0001")) for month in (JAN, february)]})
            market = files.open_market(profile, "import")
            with files.lock(market):  # January is imported
                files.place(market, [files.write_file(market, table, JAN, "GONEUSDT", []) for table in ("metrics", "premium_index")])
            low, high = (at * 10**6 for at in window)
            root = export.export_catalogs(profile, day, ["GONEUSDT"], low, high, fresh=True, root=self.cache, workers=1, tracks=(track,))["root"]
            rows = load.read_market(Path(root), ["GONEUSDT"], day, low, high)
            return run.plan(rows, parse_window(*map(utc_text, (low, low, high))), SimpleNamespace(warmup=(), funding=0),
                            {"GONEUSDT": ((low, high),)}, False, (track,))[1]

        self.assertIn(LACKING + "GONEUSDT 4 (2025-01-30 to 2025-02-02)", plan())
        early = (day_ms(date(2024, 12, 20)), end)  # its first stored minute is January 30
        found = plan(window=early)
        self.assertIn(LACKING + "GONEUSDT 45 (2024-12-20 to 2025-02-02)", found)
        self.assertEqual([text.rpartition(": ")[2] for text in found if "first stored minute" in text], ["GONEUSDT 1 (2024-12)"])
        self.assertIn(warmup.EARLY + ": GONEUSDT 2 (2024-11 to 2024-12)", plan(window=(day_ms(date(2024, 11, 20)), end)))
        self.assertFalse([text for text in plan() if "first stored minute" in text])
        for case, named, given in (
                ("it traded", "METRICS_MISSING 2025-02", {"volumes": {opens[-1]: 10**8}}),
                ("a minute is missing", "METRICS_MISSING 2025-02", {"without": opens[-9]}),
                ("a member's is imported", "METRICS_MISSING 2025-02", {"members": (JAN, february)}),
                ("a member before its first stored minute", "METRICS_MISSING 2024-12", {"window": early, "members": (date(2024, 12, 1), JAN)}),
                ("premium index before its first stored minute", "PREMIUM_INDEX_MISSING 2024-12, 2025-02", {"window": early, "track": "premium_index"}),
                ("the market day holds more of it", "METRICS_MISSING 2025-02", {"window": (opens[0], end - sources.DAY)}),
                ("another track has its own rule", "PREMIUM_INDEX_MISSING 2025-02", {"track": "premium_index"})):
            with self.subTest(case):
                caught = refused(plan, **given, error=Refusal)
                self.assertEqual(f"{caught.code} {str(caught).partition('GONEUSDT ')[2]}", named)

    def test_an_exported_ratio_is_the_value_binance_rest_shows(self):
        """ETHUSDT archive rows of 2026-11-13 00:00 and 00:05 against fapi.binance.com/futures/data at the instant they describe: an
        account ratio is the quotient of 4-decimal shares, not the archive's ratio rounded (3.6056, 3.4981)."""
        from market import writers
        for name, stored, shown in (("count_toptrader_long_short_ratio", "3.60563315", "3.6062"),
                                    ("count_long_short_ratio", "3.49812048", "3.4984"),
                                    ("count_long_short_ratio", "3.49450600", "3.4944"),
                                    # Shares at half a unit of the 4th decimal, 2026-12-22: CTKUSDT, LDOUSDT, SOPHUSDT;
                                    # POWERUSDT 4E-9 below one.
                                    ("count_long_short_ratio", "4.16129032", "4.1605"),
                                    ("count_long_short_ratio", "1.13333333", "1.1333"),
                                    ("count_toptrader_long_short_ratio", "1.90065265", "1.9005"),
                                    ("count_long_short_ratio", "1.26937477", "1.2691"),
                                    ("sum_toptrader_long_short_ratio", "1.83005800", "1.8301"),
                                    ("sum_toptrader_long_short_ratio", "1.83032500", "1.8303")):
            self.assertEqual(writers.shown_ratio(name, Decimal(stored)), Decimal(shown))
        self.assertIsNone(writers.shown_ratio("count_long_short_ratio", None))

    def test_an_account_ratio_read_from_rest_is_exported_as_rest_shows_it(self):
        """#6410: every pair of 4-decimal shares REST can show, those that add up to 1.0001 (both rounded up) included."""
        from market import writers
        name, unit = "count_long_short_ratio", Decimal("0.0001")
        for total in (10_000, 10_001):
            for short in range(1, total):
                long, down = (total - short) * unit, short * unit
                archived = metrics.archived_ratio({"longAccount": str(long), "shortAccount": str(down)})
                shown = (long / down).quantize(unit, ROUND_HALF_UP)
                if writers.shown_ratio(name, Decimal(metrics.ratio(archived, name))) != shown:
                    self.fail(f"{long} / {down}: REST shows {shown}, not the export of {archived}")
        self.assertIsNone(metrics.archived_ratio({"longAccount": "1.0000", "shortAccount": "0.0000"}))
        for shares in ({}, {"longAccount": None, "shortAccount": ""}):  # none to go by: the shown ratio, no refusal
            self.assertEqual(metrics.archived_ratio({"longShortRatio": "1.5", **shares}), "1.5")

    def test_an_account_ratio_whose_short_share_rounds_to_zero_is_none(self):
        """Above 19999 the short share is 0.0000 at 4 decimals: no value, neither a refusal nor a DivisionByZero."""
        from market import writers
        self.assertEqual(writers.shown_ratio("count_long_short_ratio", Decimal("19999")), Decimal("10000.0000"))
        for stored in ("20002", "1E+21"):
            self.assertIsNone(writers.shown_ratio("count_long_short_ratio", Decimal(stored)))

    def test_later_import_appends_days_published_since_and_records_gaps_before_the_last(self):
        profile = self.market()
        early = [date(2025, 1, 1), date(2025, 1, 3)]  # the 2nd is never published; the 4th onward not yet
        with serving(self.exchange(early)):
            first, = metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)["per_symbol"].values()
        self.assertEqual((first["from"], first["through"], first["unpublished"]),
                         ("2025-01-01", "2025-01-04", ["2025-01-02"]))
        later = early + [date(2025, 1, n) for n in range(4, 32)]
        with serving(self.exchange(later)):
            second, = metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)["per_symbol"].values()
        self.assertEqual((second["from"], second["through"], second["unpublished"]),
                         ("2025-01-04", "2025-02-01", ["2025-01-02"]))
        self.assertEqual(read(profile, "metrics").num_rows, 30 * 288)
        market = files.open_market(profile, "reader")
        facts = coverage.metrics_facts(market, date(2025, 1, 31).isoformat(), ["BTCUSDT"], START,
                                       day_ms(date(2025, 2, 1)))["BTCUSDT"]
        self.assertEqual([(part["month"], part["missing_days"]) for part in facts["months"]],
                         [("2025-01", ["2025-01-02"])])
        self.assertEqual(facts["uncovered_intervals_ms"], [[day_ms(date(2025, 1, 2)), day_ms(date(2025, 1, 3))]])
        with serving(Exchange(START)):
            caught = refused(metrics.import_month, profile, date(2025, 2, 1), self.cache, ["BTCUSDT"],
                             log=lambda _: None)
        self.assertEqual(caught.code, "ARCHIVE_NOT_PUBLISHED")

    def test_a_day_published_late_fills_in_and_the_days_held_stay(self):
        profile = self.market()
        imported = lambda: metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)["per_symbol"].values()
        with serving(self.exchange([date(2025, 1, n) for n in (1, 3)])):
            first, = imported()
        self.assertEqual((first["through"], first["unpublished"]), ("2025-01-04", ["2025-01-02"]))
        held = read(profile, "metrics")
        with serving(self.exchange([date(2025, 1, 2)])):
            second, = imported()
        self.assertEqual((second["from"], second["through"], second["unpublished"]),
                         ("2025-01-02", "2025-01-03", []))
        filled = read(profile, "metrics")
        self.assertEqual(filled.num_rows, 3 * 288)
        low, high = day_ms(date(2025, 1, 2)), day_ms(date(2025, 1, 3))
        self.assertEqual(filled.filter(pc.or_(pc.less(filled["create_time"], low),
                                              pc.greater_equal(filled["create_time"], high))).to_pylist(),
                         held.to_pylist())
        # With no archive of a day still missing, nothing lands and the import waits.
        with serving(Exchange(START)):
            caught = refused(imported)
        self.assertEqual(caught.code, "ARCHIVE_NOT_PUBLISHED")

    def test_a_recently_missing_day_holds_the_later_days_back_until_it_settles(self):
        profile = self.market()

        def on(day: date):
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return datetime(day.year, day.month, day.day, 12, tzinfo=tz)
            return patch.object(metrics, "datetime", Clock)
        imported = lambda: metrics.import_month(profile, JAN, self.cache, ["BTCUSDT"], log=lambda _: None)["per_symbol"].values()
        with serving(self.exchange([date(2025, 1, n) for n in (1, 3, 4)])), on(date(2025, 1, 5)):
            first, = imported()
        self.assertEqual((first["through"], first["unpublished"]), ("2025-01-02", []))
        self.assertEqual(read(profile, "metrics").num_rows, 288)
        # Settled, the day is a hole the archive left and the days after it land.
        with serving(self.exchange([date(2025, 1, n) for n in (3, 4)])), on(date(2025, 1, 10)):
            second, = imported()
        self.assertEqual((second["from"], second["through"], second["unpublished"]),
                         ("2025-01-03", "2025-01-05", ["2025-01-02"]))
        # With nothing before the waiting day to land, the import waits.
        with serving(self.exchange([date(2025, 1, 7)])), on(date(2025, 1, 8)):
            caught = refused(imported)
        self.assertEqual(caught.code, "ARCHIVE_NOT_PUBLISHED")
        self.assertEqual(read(profile, "metrics").num_rows, 3 * 288)

    def test_a_refused_contract_writes_nothing_and_names_the_earlier_contract(self):
        profile = self.market()
        days = [date(2025, 1, n) for n in range(1, 32)]
        exchange = self.exchange(days)
        for day in days:
            put(exchange, day, day_text(day, "ETHUSDT"), "ETHUSDT")
        checked = files.contract_rows
        with serving(exchange), patch.object(files, "contract_rows", side_effect=lambda table, month, symbol, rows: (
                checked(table, month, symbol, rows) if symbol == "BTCUSDT" else self.raising("SCALE_LOSS"))):
            caught = refused(metrics.import_month, profile, JAN, self.cache, ["ETHUSDT", "BTCUSDT"], log=lambda _: None)
        self.assertEqual(caught.code, "SCALE_LOSS")
        self.assertIn("written meanwhile: BTCUSDT", caught.message)
        stored = read(profile, "metrics")["symbol"].to_pylist()
        self.assertEqual((set(stored), len(stored)), ({"BTCUSDT"}, 31 * 288))
        self.assertEqual([path.name for path in (Path(profile["root"]) / "metrics").iterdir()], ["2025-01.parquet"])
