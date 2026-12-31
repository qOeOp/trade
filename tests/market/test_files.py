"""The market directory (market.files) on throwaway directories."""

from datetime import date
from decimal import Decimal
import os
import shutil
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

from market import directory as market_directory, files, importers, schema, universe
from shared import clock
from shared.errors import Refusal
from tests.helpers import bind_mounted, tempdir


DAY = files.DAY
JAN = 1_735_689_600_000  # 2025-01-01T00:00Z
FEB = JAN + 31 * DAY
JAN_1, FEB_1 = date(2025, 1, 1), date(2025, 2, 1)


def trades(symbol: str, times: list[int]) -> pa.RecordBatch:
    ids = list(range(len(times)))
    return pa.record_batch({"symbol": [symbol] * len(times), "transact_time": times, "agg_trade_id": ids,
                            "price": [100] * len(times), "quantity": [1] * len(times), "first_trade_id": ids,
                            "last_trade_id": ids, "is_buyer_maker": [True] * len(times)})


def bars(rows: list[tuple[str, str, int, int]]) -> pa.RecordBatch:
    symbol, price_type, ts_open, volume = zip(*rows, strict=False)
    return pa.record_batch({"symbol": list(symbol), "price_type": list(price_type), "ts_open": list(ts_open),
                            "open": [10] * len(rows), "high": [12] * len(rows), "low": [9] * len(rows),
                            "close": [11] * len(rows), "volume": list(volume)})


def members(month: date, symbols: list[str], rule: str = universe.RULE) -> pa.RecordBatch:
    return pa.record_batch({"universe_rule": [rule] * len(symbols), "month": pa.array([month] * len(symbols)),
                            "symbol": symbols})


def terms(symbol: str, at: int) -> pa.RecordBatch:
    nothing = pa.array([None], pa.string())
    return pa.record_batch({"symbol": [symbol], "observed_at": [at], "terms_source": ["exchange_info"],
                            "price_increment": ["0.1"], "size_increment": ["0.001"], "min_quantity": nothing,
                            "max_quantity": nothing, "max_market_quantity": nothing, "min_notional": nothing,
                            "min_price": nothing, "max_price": nothing,
                            "classification": ['{"contract_type": "PERPETUAL", "underlying_type": "COIN"}']})


def rows_of(table: str, **columns) -> pa.RecordBatch:
    return pa.record_batch(columns, schema=schema.TABLES[table].schema)


def metrics(symbol: str, times: list[int]) -> pa.RecordBatch:
    nothing = [None] * len(times)
    return rows_of("metrics", symbol=[symbol] * len(times), create_time=times, sum_open_interest=[Decimal(1)] * len(times),
                   count_toptrader_long_short_ratio=nothing, sum_toptrader_long_short_ratio=nothing,
                   count_long_short_ratio=nothing)


def klines(symbol: str, times: list[int]) -> pa.RecordBatch:
    ones = [1] * len(times)
    return rows_of("kline", symbol=[symbol] * len(times), interval=["1h"] * len(times), ts_open=times, open=ones, high=ones,
                   low=ones, close=ones, volume=ones)


def prices(symbol: str, times: list[int]) -> pa.RecordBatch:
    return rows_of("index_price", symbol=[symbol] * len(times), ts_open=times, close=[1] * len(times))


def premiums(symbol: str, times: list[int]) -> pa.RecordBatch:
    return rows_of("premium_index", symbol=[symbol] * len(times), ts_open=times, close=[-1] * len(times))


class Directory(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup)
        self.profile = {"name": "market", "holds": "market", "root": str(self.root)}

    def importer(self) -> files.Market:
        return files.open_market(self.profile, "import")

    def write(self, specs: list[tuple]) -> None:
        """Files of (table, month, symbol, batches) written and placed in the order given."""
        market = self.importer()
        with files.lock(market):
            files.place(market, [files.write_file(market, *spec) for spec in specs])

    def rows(self, market_day: str | None, table: str, **filters) -> pa.Table:
        market = files.open_market(self.profile, "reader")
        batches = list(files.read_table(market, market_day, table, **filters))
        return pa.Table.from_batches(batches, schema.TABLES[table].schema)

    def refusal(self, code: str):
        test = self

        class Refused:
            def __enter__(self):
                return self

            def __exit__(self, kind, error, trace):
                test.assertIsInstance(error, Refusal, f"expected {code}")
                test.assertEqual(error.code, code, error.message)
                return True
        return Refused()


class WriteAndRead(Directory):
    def test_paths_say_what_the_files_hold_and_read_back_in_key_order(self):
        self.write([("agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", [JAN, JAN + 5])]),
                    ("agg_trade", JAN_1, "ETHUSDT", [trades("ETHUSDT", [JAN + 1])]),
                    ("agg_trade", FEB_1, "BTCUSDT", [trades("BTCUSDT", [FEB + 2])])])
        self.assertTrue((self.root / "agg_trade" / "2025-01" / "BTCUSDT.parquet").is_file())
        self.assertTrue((self.root / "agg_trade" / "2025-02" / "BTCUSDT.parquet").is_file())
        table = self.rows(None, "agg_trade")
        self.assertEqual(list(zip(table["symbol"].to_pylist(), table["transact_time"].to_pylist(), strict=False)),
                         [("BTCUSDT", JAN), ("BTCUSDT", JAN + 5), ("BTCUSDT", FEB + 2), ("ETHUSDT", JAN + 1)])
        self.assertEqual(self.rows(None, "agg_trade", symbols=["BTCUSDT"], start_ms=JAN + 1, end_ms=FEB + DAY)
                         ["transact_time"].to_pylist(), [JAN + 5, FEB + 2])
        self.assertEqual(self.rows(None, "metrics").num_rows, 0)

    def test_files_of_several_contracts_are_gathered_in_key_order(self):
        self.write([("bar", date(2024, 12, 1), None, [bars([("BTCUSDT", "LAST", JAN - DAY, 1)])]),
                    ("bar", JAN_1, None, [bars([("BTCUSDT", "LAST", JAN, 1), ("BTCUSDT", "MARK", JAN, 0),
                                                ("ETHUSDT", "LAST", JAN, 1)])])])
        table = self.rows(None, "bar", symbols=["BTCUSDT"])
        self.assertEqual(list(zip(table["price_type"].to_pylist(), table["ts_open"].to_pylist(), strict=False)),
                         [("LAST", JAN - DAY), ("LAST", JAN), ("MARK", JAN)])

    def test_row_groups_are_skipped_only_outside_the_request(self):
        times = [JAN + i for i in range(5)]
        with patch.object(files, "ROW_GROUP", 2):
            self.write([("agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", times)])])
        self.assertEqual(pq.ParquetFile(self.root / "agg_trade" / "2025-01" / "BTCUSDT.parquet").num_row_groups, 3)
        for start, end in ((JAN + 1, JAN + 2), (JAN + 2, JAN + 4), (JAN + 1, JAN + 3), (JAN + 4, FEB), (JAN, JAN + 1),
                           (JAN + 5, FEB)):
            self.assertEqual(self.rows(None, "agg_trade", start_ms=start, end_ms=end)["transact_time"].to_pylist(),
                             [time for time in times if start <= time < end], (start, end))

    def test_an_import_reads_what_it_has_written_and_nobody_else_does(self):
        self.write([("funding", JAN_1, None, [rows_of("funding", symbol=["BTCUSDT"], funding_time=[JAN],
                                                      rate=[Decimal("0.1")])])])
        market = self.importer()
        with files.lock(market):
            files.write_file(market, "funding", JAN_1, None, [rows_of(
                "funding", symbol=["BTCUSDT"], funding_time=[JAN + 1], rate=[Decimal("0.2")])])
            files.write_file(market, "funding", FEB_1, None, [rows_of(
                "funding", symbol=["BTCUSDT"], funding_time=[FEB], rate=[Decimal("0.3")])])
            mine = pa.Table.from_batches(list(files.read_table(market, None, "funding")))
            self.assertEqual(mine["funding_time"].to_pylist(), [JAN + 1, FEB])
            self.assertEqual(self.rows(None, "funding")["funding_time"].to_pylist(), [JAN])
        # Unplaced: the temporary files are gone, the file as it was.
        self.assertEqual(self.rows(None, "funding")["funding_time"].to_pylist(), [JAN])
        self.assertEqual(sorted(path.name for path in (self.root / "funding").iterdir()), ["2025-01.parquet"])


class PoolFiles(Directory):
    """A table whose month file holds every contract, each in its own row group (#6630)."""

    def held(self, table: str, **filters) -> dict[str, files.Held]:
        market = files.open_market(self.profile, "reader")
        return {str(entry.symbol): entry.held for entry in files.entries(market, table, **filters)}

    def add(self, table: str, rows: dict[str, list[pa.RecordBatch]], only=None) -> None:
        market = self.importer()
        with files.lock(market):
            files.place(market, [files.write_contracts(market, table, JAN_1, {
                symbol: files.contract_rows(table, JAN_1, symbol, batches) for symbol, batches in rows.items()}, only)])

    def test_a_month_is_one_file_and_a_write_leaves_the_contracts_it_does_not_name_as_they_were(self):
        self.add("metrics", {"ETHUSDT": [metrics("ETHUSDT", [JAN, JAN + DAY])], "BTCUSDT": [metrics("BTCUSDT", [JAN])], "OLDUSDT": []})
        nulls = lambda count: {name: count for name in schema.METRICS_VALUES[1:]}  # noqa: E731
        self.assertEqual(self.held("metrics"), {"BTCUSDT": files.Held(1, JAN, JAN, nulls(1)), "ETHUSDT": files.Held(2, JAN, JAN + DAY, nulls(2)),
                                                "OLDUSDT": files.Held(nulls=nulls(0))})
        eth = self.rows(None, "metrics", symbols=["ETHUSDT"])
        self.add("metrics", {"OLDUSDT": [metrics("OLDUSDT", [JAN])], "BTCUSDT": [metrics("BTCUSDT", [JAN, JAN + 300_000])], "NEWUSDT": []})
        self.assertEqual({symbol: held.rows for symbol, held in self.held("metrics").items()},
                         {"BTCUSDT": 2, "ETHUSDT": 2, "NEWUSDT": 0, "OLDUSDT": 1})
        self.assertEqual(self.rows(None, "metrics", symbols=["ETHUSDT"]), eth)
        self.assertEqual(self.rows(None, "metrics")["symbol"].to_pylist(), ["BTCUSDT"] * 2 + ["ETHUSDT"] * 2 + ["OLDUSDT"])
        self.assertEqual([path.relative_to(self.root).as_posix() for path in self.root.rglob("*.parquet")], ["metrics/2025-01.parquet"])
        self.add("metrics", {}, only={"ETHUSDT", "NEWUSDT"})
        self.assertEqual(self.held("metrics").keys(), {"ETHUSDT", "NEWUSDT"})

    def test_contracts_given_as_functions_are_merged_one_at_a_time(self):
        """#6630: a whole pool's month merged at once held two copies of it, near the import container's limit."""
        self.add("kline", {"BTCUSDT": [klines("BTCUSDT", [JAN])]})
        market, steps = self.importer(), []

        def merged(symbol):
            def rows(stored):
                steps.append(("merged", symbol, stored.num_rows))
                return files.contract_rows("kline", JAN_1, symbol, [*stored.to_batches(), klines(symbol, [JAN + DAY])])
            return rows
        with files.lock(market), patch.object(pq.ParquetWriter, "write_table", autospec=True) as write:
            write.side_effect = lambda own, table, **more: steps.append(("written", table["symbol"][0].as_py(), table.num_rows))
            files.write_contracts(market, "kline", JAN_1, {name: merged(name) for name in ("ETHUSDT", "BTCUSDT")})
        self.assertEqual(steps, [("merged", "BTCUSDT", 1), ("written", "BTCUSDT", 2), ("merged", "ETHUSDT", 0), ("written", "ETHUSDT", 1)])

    def test_a_contract_without_rows_is_named_only_where_none_differs_from_not_imported(self):
        self.add("kline", {"BTCUSDT": [klines("BTCUSDT", [JAN])], "ETHUSDT": []})
        self.assertEqual(self.held("kline").keys(), {"BTCUSDT"})
        self.add("index_price", {"BTCUSDT": []})  # a month file of absent contracts alone (crosscheck.preliminary)
        market = files.open_market(self.profile, "reader")
        self.assertEqual((files.track_months(market, "2025-01-31", "index_price"), files.pool_latest(market, "index_price"),
                          self.rows(None, "index_price").num_rows), ([("2025-01", "BTCUSDT")], {}, 0))

    def test_rows_that_break_a_rule_are_refused_before_the_month_file_is_begun(self):
        for symbol, batch in (("ETHUSDT", metrics("BTCUSDT", [JAN])), ("BTCUSDT", metrics("BTCUSDT", [FEB])),
                              ("BTCUSDT", metrics("BTCUSDT", [JAN + DAY, JAN])), ("BTCUSDT", klines("BTCUSDT", [JAN]))):
            with self.refusal("CHECK_FAILED"):
                files.contract_rows("metrics", JAN_1, symbol, [batch])

    def test_a_killed_write_leaves_the_month_as_it_was_and_an_earlier_versions_directory_is_not_a_month(self):
        self.add("kline", {"BTCUSDT": [klines("BTCUSDT", [JAN])]})
        before = (self.root / "kline/2025-01.parquet").read_bytes()
        market = self.importer()
        with self.assertRaises(KeyboardInterrupt), files.lock(market):
            files.write_contracts(market, "kline", JAN_1, {"ETHUSDT": files.contract_rows("kline", JAN_1, "ETHUSDT", [klines("ETHUSDT", [JAN])])})
            self.assertEqual({entry.symbol for entry in files.entries(market, "kline")}, {"BTCUSDT", "ETHUSDT"})  # the import's own view
            raise KeyboardInterrupt
        (self.root / "kline/2024-12").mkdir()
        pq.write_table(pa.Table.from_batches([klines("BTCUSDT", [JAN - DAY])]), self.root / "kline/2024-12/BTCUSDT.parquet")
        self.assertEqual((self.root / "kline/2025-01.parquet").read_bytes(), before)
        self.assertEqual(self.rows(None, "kline")["ts_open"].to_pylist(), [JAN])
        self.assertEqual(market_directory.retired(self.root), [self.root / "kline"])

    def test_what_a_gather_read_stands_unless_its_own_contracts_rows_changed(self):
        self.add("kline", {"BTCUSDT": [klines("BTCUSDT", [JAN])]})
        market = files.open_market(self.profile, "reader")

        def basis() -> files.Basis:
            found = files.Basis(market)
            found.read("kline", JAN_1, lambda: files.month_rows(market, "kline", JAN_1, ["BTCUSDT"])["BTCUSDT"])
            return found
        first = basis()
        self.add("kline", {"ETHUSDT": [klines("ETHUSDT", [JAN])]})
        self.assertTrue(first.stands())
        self.add("kline", {"BTCUSDT": [klines("BTCUSDT", [JAN, JAN + 3_600_000])]})
        self.assertFalse(first.stands())
        self.assertTrue(basis().stands())


class Commits(Directory):

    def test_resolve_day(self):
        with self.refusal("MARKET_EMPTY"):
            files.resolve_day(self.importer(), None)
        self.write([("bar", JAN_1, None, [bars([("BTCUSDT", "LAST", JAN, 1), ("BTCUSDT", "LAST", JAN + 2 * DAY, 1)])])])
        market = files.open_market(self.profile, "reader")
        newest = date(2025, 1, 3).isoformat()
        for ref in (None, "", "head", newest):
            self.assertEqual(files.resolve_day(market, ref), newest)
        self.assertEqual(files.resolve_day(market, JAN_1.isoformat()), JAN_1.isoformat())
        self.assertIsNone(files.parse_day(None))
        for ref in (date(2025, 1, 4).isoformat(), "2025-02-30", "20250103000000000000000000000000", "2025-01-03T00",
                    "2025-1-3", " 2025-01-03", "20250103", "nope", "main", "0" * 32):
            with self.refusal("MARKET_DAY_UNRESOLVED"):
                files.resolve_day(market, ref)

    def test_the_newest_day_is_the_earlier_of_bars_and_followed_metrics(self):
        self.write([("bar", JAN_1, None, [bars([("BTCUSDT", "LAST", JAN + 9 * DAY, 1)])])])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.latest_day(market), date(2025, 1, 10))
        self.write([("metrics", JAN_1, "BTCUSDT", [metrics("BTCUSDT", [JAN + 7 * DAY])]),
                    ("metrics", JAN_1, "ETHUSDT", [metrics("ETHUSDT", [JAN + 8 * DAY])])])
        self.assertEqual(files.latest_day(market), date(2025, 1, 8))
        self.assertEqual(files.resolve_day(market, date(2025, 1, 8).isoformat()), date(2025, 1, 8).isoformat())
        self.write([("universe_month", JAN_1, None, [members(JAN_1, ["BTCUSDT", "ETHUSDT"])])])
        for symbol, day, newest in (("BTCUSDT", 6, 7), ("ETHUSDT", 9, 7), ("BTCUSDT", 9, 8)):  # the premium index too: the earliest of all
            self.write([("premium_index", JAN_1, symbol, [premiums(symbol, [JAN + day * DAY])])])
            self.assertEqual(files.latest_day(market), date(2025, 1, newest))

    def test_track_months_are_the_contract_months_a_market_day_sees(self):
        """#3759: a line's coverage counts a contract month only when the tables its runs require hold it."""
        self.write([("metrics", JAN_1, "BTCUSDT", [metrics("BTCUSDT", [JAN + DAY])]),
                    ("metrics", FEB_1, "BTCUSDT", [metrics("BTCUSDT", [FEB + DAY])]),
                    ("metrics", FEB_1, "ETHUSDT", [metrics("ETHUSDT", [FEB + DAY])])])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.track_months(market, date(2025, 1, 31).isoformat(), "metrics"), [("2025-01", "BTCUSDT")])
        self.assertEqual(sorted(files.track_months(market, date(2025, 2, 1).isoformat(), "metrics")),
                         [("2025-01", "BTCUSDT"), ("2025-02", "BTCUSDT"), ("2025-02", "ETHUSDT")])
        self.assertEqual(files.track_months(market, date(2025, 2, 1).isoformat(), "agg_trade"), [])

    def test_a_contract_whose_metrics_stopped_long_ago_holds_nothing_back(self):
        self.write([("bar", FEB_1, None, [bars([("BTCUSDT", "LAST", FEB + 9 * DAY, 1)])]),
                    ("metrics", date(2024, 6, 1), "OLDUSDT", [metrics("OLDUSDT", [JAN - 200 * DAY])]),
                    ("metrics", FEB_1, "BTCUSDT", [metrics("BTCUSDT", [FEB + 9 * DAY])])])
        self.assertEqual(files.latest_day(files.open_market(self.profile, "reader")), date(2025, 2, 10))

    def test_a_contract_whose_trades_ended_with_its_metrics_holds_nothing_back(self):
        """#3977: a delisted contract's last metrics day is its last bar day; one still trading holds the head back, for SETTLE_DAYS."""
        self.write([("bar", FEB_1, None, [bars([("BTCUSDT", "LAST", FEB + 9 * DAY, 1), ("DELUSDT", "LAST", FEB + 2 * DAY, 1),
                                                ("DELUSDT", "LAST", FEB + 9 * DAY, 0),  # Binance goes on giving its minutes
                                                ("ETHUSDT", "LAST", FEB + 9 * DAY, 1)])]),
                    ("metrics", FEB_1, "BTCUSDT", [metrics("BTCUSDT", [FEB + 9 * DAY])]),
                    ("metrics", FEB_1, "DELUSDT", [metrics("DELUSDT", [FEB + 2 * DAY])])])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.latest_day(market), date(2025, 2, 10))
        self.write([("metrics", FEB_1, "NEWUSDT", [metrics("NEWUSDT", [FEB + 7 * DAY])])])
        with patch.object(files, "file_batches", wraps=files.file_batches) as read:  # within SETTLE_DAYS: no bar read
            self.assertEqual(files.latest_day(market), date(2025, 2, 8))
        self.assertEqual({tuple(call.args[2]) for call in read.call_args_list}, {("DELUSDT",)})
        self.write([("metrics", FEB_1, "ETHUSDT", [metrics("ETHUSDT", [FEB + 4 * DAY])])])
        self.assertEqual(files.latest_day(market), date(2025, 2, 8))
        self.assertEqual(files.followed_metrics(market)["ETHUSDT"], date(2025, 2, 5))  # still asked for
        self.write([("bar", FEB_1, None, [bars([("BTCUSDT", "LAST", FEB + 9 * DAY, 1), ("DELUSDT", "LAST", FEB + 9 * DAY, 1)])])])
        self.assertIn("DELUSDT", files.followed_metrics(market))  # its trading resumed

    def test_only_a_member_still_trading_holds_the_newest_day_back_for_its_premium_index_and_never_past_settle_days(self):
        def traded(symbol, *days):
            return [(symbol, "LAST", FEB + day * DAY, 1) for day in days]
        quiet = [("DELUSDT", "LAST", FEB + 9 * DAY, 0)]  # delisted: Binance goes on giving its minutes
        self.write([("universe_month", JAN_1, None, [members(JAN_1, ["BTCUSDT", "OUTUSDT"])]),
                    ("universe_month", FEB_1, None, [members(FEB_1, ["BTCUSDT", "DELUSDT", "ETHUSDT"])]),
                    ("bar", FEB_1, None, [bars([*traded("BTCUSDT", 9), *traded("DELUSDT", 7), *quiet, *traded("ETHUSDT", 9)])]),
                    *(("premium_index", FEB_1, symbol, [premiums(symbol, [FEB + day * DAY])])
                      for symbol, day in (("BTCUSDT", 9), ("DELUSDT", 7), ("ETHUSDT", 9)))])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.latest_day(market), date(2025, 2, 10))
        self.write([("premium_index", FEB_1, "ETHUSDT", [premiums("ETHUSDT", [FEB + 7 * DAY])])])
        self.assertEqual(files.latest_day(market), date(2025, 2, 8))
        self.write([("premium_index", FEB_1, "ETHUSDT", [premiums("ETHUSDT", [FEB + 9 * DAY])]),
                    *(("index_price", FEB_1, symbol, [prices(symbol, [FEB + day * DAY])])
                      for symbol, day in (("BTCUSDT", 9), ("DELUSDT", 7), ("ETHUSDT", 8)))])
        self.assertEqual(files.latest_day(market), date(2025, 2, 9), "the index price likewise")
        self.write([("bar", FEB_1, None, [bars([*traded("BTCUSDT", 19), *traded("ETHUSDT", 19)])])])  # the source stopped
        self.assertEqual(files.latest_day(market), date(2025, 2, 17))
        with patch.object(files, "pool_latest", wraps=files.pool_latest) as read:  # an earlier day opens none of its files
            self.assertEqual(files.resolve_day(market, "2025-02-16"), "2025-02-16")
            self.assertEqual({call.args[1] for call in read.call_args_list}, {"metrics"})
            self.assertEqual(files.resolve_day(market, "2025-02-17"), "2025-02-17")
            self.assertEqual({call.args[1] for call in read.call_args_list}, {"metrics", "premium_index", "index_price"})
            with self.refusal("MARKET_DAY_UNRESOLVED"):
                files.resolve_day(market, "2025-02-18")

    def test_a_contract_no_longer_a_member_holds_nothing_back_for_its_premium_index(self):
        self.write([("universe_month", JAN_1, None, [members(JAN_1, ["BTCUSDT", "OUTUSDT"])]),
                    ("universe_month", FEB_1, None, [members(FEB_1, ["BTCUSDT", "ETHUSDT"])]),
                    ("bar", FEB_1, None, [bars([(symbol, "LAST", FEB + DAY, 1) for symbol in ("BTCUSDT", "ETHUSDT", "OUTUSDT")])]),
                    ("premium_index", JAN_1, "OUTUSDT", [premiums("OUTUSDT", [FEB - DAY])]),
                    ("premium_index", JAN_1, "BTCUSDT", [premiums("BTCUSDT", [FEB - DAY])]),
                    ("premium_index", FEB_1, "BTCUSDT", [premiums("BTCUSDT", [FEB + DAY])]),
                    ("premium_index", FEB_1, "ETHUSDT", [premiums("ETHUSDT", [FEB + DAY])])])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.latest_day(market), date(2025, 2, 2))
        self.write([("universe_month", FEB_1, None, [members(FEB_1, ["BTCUSDT", "ETHUSDT", "OUTUSDT"])])])
        self.assertEqual(files.latest_day(market), date(2025, 1, 31))  # a member: its first day of the month is late

    def test_a_contract_with_klines_and_no_member_holds_the_newest_day_back_from_its_listing(self):
        self.write([("universe_month", FEB_1, None, [members(FEB_1, ["BTCUSDT"])]),
                    ("bar", FEB_1, None, [bars([(symbol, "LAST", FEB + day * DAY, 1) for symbol in ("BTCUSDT", "NEWUSDT")
                                                for day in (8, 9)])]),
                    ("kline", FEB_1, "NEWUSDT", [klines("NEWUSDT", [FEB + 9 * DAY])]),
                    ("premium_index", FEB_1, "BTCUSDT", [premiums("BTCUSDT", [FEB + 9 * DAY])])])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.latest_day(market), date(2025, 2, 9), "listed on the 10th, whose rows are late")
        self.write([("premium_index", FEB_1, "NEWUSDT", [premiums("NEWUSDT", [FEB + 9 * DAY])])])
        self.assertEqual(files.latest_day(market), date(2025, 2, 10))

    def test_a_months_last_day_waits_for_the_next_months_members(self):
        last = date(2025, 1, 31)
        self.write([("bar", JAN_1, None, [bars([("BTCUSDT", "LAST", clock.day_ms(last), 1)])])])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.latest_day(market), date(2025, 1, 30))
        with self.refusal("MARKET_DAY_UNRESOLVED"):
            files.resolve_day(market, last.isoformat())
        self.write([("universe_month", FEB_1, None, [members(FEB_1, ["BTCUSDT"])])])
        self.assertEqual(files.latest_day(market), last)
        self.assertEqual(files.resolve_day(market, None), last.isoformat())

    def test_reads_at_a_market_day_end_with_its_day_per_table(self):
        day = JAN + 2 * DAY  # 2025-01-03
        market_day = date(2025, 1, 3).isoformat()
        self.write([("bar", JAN_1, None, [bars([("BTCUSDT", "LAST", day + DAY - 60_000, 1), ("BTCUSDT", "LAST", day + DAY, 1)])]),
                    ("universe_month", JAN_1, None, [members(JAN_1, ["BTCUSDT"])]),
                    ("universe_month", FEB_1, None, [members(FEB_1, ["ETHUSDT"])]),
                    ("instrument", None, None, [terms("BTCUSDT", day + 2 * DAY - 1)]),
                    ("metrics", JAN_1, "BTCUSDT", [metrics("BTCUSDT", [day + DAY - 300_000, day + DAY])])])
        self.assertEqual(self.rows(market_day, "bar")["ts_open"].to_pylist(), [day + DAY - 60_000])
        self.assertEqual(self.rows(market_day, "metrics")["create_time"].to_pylist(), [day + DAY - 300_000])
        self.assertEqual(self.rows(market_day, "universe_month")["symbol"].to_pylist(), ["BTCUSDT"])
        # The universe through the month of the day after: the eve of a month reads its members.
        self.assertEqual(self.rows(date(2025, 1, 30).isoformat(), "universe_month").num_rows, 1)
        self.assertEqual(self.rows(date(2025, 1, 31).isoformat(), "universe_month").num_rows, 2)
        # Terms observed through the day after the market day: its data is imported then.
        self.assertEqual(self.rows(market_day, "instrument").num_rows, 1)
        self.assertEqual(self.rows(date(2025, 1, 2).isoformat(), "instrument").num_rows, 0)


class Refusals(Directory):
    def test_row_rules_key_order_interval_and_contract(self):
        market = self.importer()
        with files.lock(market):
            for batch, symbol in ((trades("BTCUSDT", [JAN + 2, JAN + 1]), "BTCUSDT"),
                                  (trades("BTCUSDT", [FEB]), "BTCUSDT"),
                                  (trades("ETHUSDT", [JAN]), "BTCUSDT"),
                                  (trades("BTCUSDT", [JAN]).drop_columns(["price"]), "BTCUSDT")):
                with self.refusal("CHECK_FAILED"):
                    files.write_file(market, "agg_trade", JAN_1, symbol, [batch])
            with self.refusal("CHECK_FAILED"):  # keys must rise across batches too
                files.write_file(market, "agg_trade", JAN_1, "BTCUSDT",
                                 [trades("BTCUSDT", [JAN + 1]), trades("BTCUSDT", [JAN + 1])])
        self.assertEqual(list((self.root / "agg_trade" / "2025-01").iterdir()), [])  # no temporary left

    def test_row_rules_of_other_tables(self):
        market = self.importer()
        with files.lock(market):
            for table, month, batch in (("bar", JAN_1, bars([("BTCUSDT", "MARK", JAN, 5)])),
                                        ("bar", JAN_1, bars([("BTCUSDT", "BID", JAN, 0)])),
                                        ("universe_month", JAN_1, members(date(2025, 1, 2), ["BTCUSDT"])),
                                        ("funding", JAN_1, rows_of("funding", symbol=["BTCUSDT"], funding_time=[JAN],
                                                                   rate=[Decimal(1)])),
                                        ("instrument", None, terms("BTCUSDT", JAN).set_column(
                                            11, "classification", pa.array([None], pa.string()))),
                                        ("instrument", None, terms("BTCUSDT", JAN).set_column(
                                            2, "terms_source", pa.array(["x"]))),
                                        ("metrics", JAN_1, metrics("BTCUSDT", [JAN + 60_000])),
                                        ("index_price", JAN_1, prices("BTCUSDT", [JAN + 60_000])),
                                        ("index_price", JAN_1, premiums("BTCUSDT", [JAN])),  # not above 0
                                        ("metrics", JAN_1, rows_of("metrics", symbol=["BTCUSDT"], create_time=[JAN],
                                                                   sum_open_interest=[Decimal(1)],
                                                                   count_toptrader_long_short_ratio=[Decimal(-1)],
                                                                   sum_toptrader_long_short_ratio=[None],
                                                                   count_long_short_ratio=[None]))):
                symbol = "BTCUSDT" if table in ("metrics", "index_price") else None
                with self.refusal("CHECK_FAILED"):
                    files.write_file(market, table, month, symbol, [batch])
            # A null ratio keeps its rule.
            files.write_file(market, "metrics", JAN_1, "BTCUSDT", [metrics("BTCUSDT", [JAN])])

    def test_lock_is_exclusive_and_required(self):
        market, other = self.importer(), self.importer()
        with self.assertRaises(RuntimeError):
            files.write_file(market, "agg_trade", JAN_1, "BTCUSDT", [])
        with files.lock(market):
            with self.refusal("CONCURRENT_IMPORT"), files.lock(other):
                pass
            with self.assertRaises(RuntimeError), files.lock(market):
                pass
        with self.assertRaises(ValueError):
            files.open_market(self.profile, "writer")

    def test_on_a_bind_mount_the_lock_lies_in_trade_locks_and_without_it_is_refused(self):
        """#5884: an flock on a Docker Desktop bind mount of the market directory does not exclude a second import."""
        market, other, elsewhere = self.importer(), self.importer(), tempdir(self.addCleanup) / "locks"
        with bind_mounted(self.addCleanup, self.root):
            with patch.dict(os.environ, {"TRADE_LOCKS": ""}), self.refusal("LOCK_UNSAFE"), files.lock(market):
                pass
            with patch.dict(os.environ, {"TRADE_LOCKS": str(elsewhere)}), files.lock(market):
                with self.refusal("CONCURRENT_IMPORT"), files.lock(other):
                    pass
        self.assertEqual([path.name[:7] for path in elsewhere.iterdir()], ["market-"])

    def test_a_killed_import_leaves_nothing_the_next_one_keeps(self):
        (self.root / "bar").mkdir()
        leftover = self.root / "bar" / ".abc.tmp"
        leftover.write_bytes(b"half")
        market = self.importer()
        with files.lock(market):
            self.assertFalse(leftover.exists())

    def test_a_file_changed_under_the_import_places_nothing(self):
        # A writer the lock does not reach: a process on the host beside the container's.
        self.write([("agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", [JAN])]),
                    ("agg_trade", JAN_1, "ETHUSDT", [trades("ETHUSDT", [JAN])])])
        target = self.root / "agg_trade" / "2025-01" / "ETHUSDT.parquet"
        before = (self.root / "agg_trade" / "2025-01" / "BTCUSDT.parquet").read_bytes()
        market = self.importer()
        with files.lock(market):
            first = files.write_file(market, "agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", [JAN + 1])])
            second = files.write_file(market, "agg_trade", JAN_1, "ETHUSDT", [trades("ETHUSDT", [JAN + 1])])
            copy = target.with_name("copy")
            shutil.copy(target, copy)
            os.replace(copy, target)
            with self.refusal("CONCURRENT_IMPORT"):
                files.place(market, [first, second])
        self.assertEqual((self.root / "agg_trade" / "2025-01" / "BTCUSDT.parquet").read_bytes(), before)

    def test_a_contract_file_a_worker_wrote_and_the_import_could_not_place_is_removed(self):
        target = self.root / "agg_trade" / "2025-01" / "BTCUSDT.parquet"

        def write(job):  # a worker's market, as importers.contract_files' pool runs it
            written = files.write_file(importers.worker_market(job), "agg_trade", JAN_1, job["symbol"],
                                       [trades(job["symbol"], [JAN])])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"another writer")
            return {"written": written, "result": {}}
        market = self.importer()
        with files.lock(market), self.refusal("CONCURRENT_IMPORT"):
            importers.contract_files(market, [{"root": str(self.root), "symbol": "BTCUSDT"}], write, 1, lambda line: None)
        self.assertEqual(list(self.root.rglob(".*.tmp")), [])

    def test_a_file_read_before_it_changed_is_checked_from_the_read(self):
        self.write([("agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", [JAN])])])
        target = self.root / "agg_trade" / "2025-01" / "BTCUSDT.parquet"
        market = self.importer()
        with files.lock(market):
            list(files.read_table(market, None, "agg_trade"))
            real = files.Path.stat

            def renumbered(path, *args, **kwargs):  # Docker Desktop's bind mounts renumber an unchanged file (#5337)
                found = real(path, *args, **kwargs)
                return SimpleNamespace(st_ino=found.st_ino + 1, st_ctime_ns=found.st_ctime_ns,
                                       st_mtime_ns=found.st_mtime_ns, st_size=found.st_size)
            written = files.write_file(market, "agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", [JAN])])
            with patch.object(files.Path, "stat", renumbered):
                files.place(market, [written])
            before = target.stat()
            copy = target.with_name("copy")
            shutil.copy2(target, copy)  # the same bytes, size and mtime: only the replacement's ctime tells
            os.replace(copy, target)
            self.assertEqual((target.stat().st_mtime_ns, target.stat().st_size), (before.st_mtime_ns, before.st_size))
            written = files.write_file(market, "agg_trade", JAN_1, "BTCUSDT", [trades("BTCUSDT", [JAN + 1])])
            with self.refusal("CONCURRENT_IMPORT"):
                files.place(market, [written])

    def test_data_tests(self):
        eve = JAN - DAY
        self.write([("bar", date(2024, 12, 1), None, [bars([("BTCUSDT", "LAST", eve, 0), ("ETHUSDT", "LAST", eve, 3)])]),
                    ("instrument", None, None, [terms("ETHUSDT", eve)])])
        market = self.importer()
        with files.lock(market):
            # BTCUSDT's terms are computed from its minutes; XRPUSDT has neither terms nor minutes
            written = files.write_file(market, "universe_month", JAN_1, None,
                                       [members(JAN_1, ["BTCUSDT", "ETHUSDT", "XRPUSDT"])])
            self.assertEqual(sorted(market_directory.data_tests(market, universe.RULE)),
                             ["universe_members_have_terms", "universe_members_traded_on_the_eve"])
            written = files.write_file(market, "universe_month", JAN_1, None, [members(JAN_1, ["ETHUSDT"], "another-rule")])
            self.assertEqual(market_directory.data_tests(market, universe.RULE), ["universe_rule_is_recorded"])
            written = files.write_file(market, "universe_month", JAN_1, None, [members(JAN_1, ["ETHUSDT"])])
            self.assertEqual(market_directory.data_tests(market, universe.RULE), [])
            files.place(market, [written])
