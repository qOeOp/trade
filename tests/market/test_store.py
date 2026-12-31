"""A market directory imported month by month from a stand-in exchange: stitching, the universe rule, the
import's refusals, backfills, and its reads: freshness, membership, coverage, daily returns and a Catalog
export the engine streams whole."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from market import (coverage, export, files, follow, history, importers, instrument, kline_flow, klines, lifecycle, quotes, read, schema,
                    series, sources, store, universe, writers)
from engine import config as engine_config
from engine.config import utc_text
from engine.load import COVERAGE_FORMAT
from shared.errors import Refusal
from shared.refusals import refuse
from registration import inputs
from shared import clock
from tests.market.directory import directory, forged, read as rows, seed, seed_klines
from tests.market.test_files import premiums
from tests.market.exchange import DAY, MINUTE, Exchange, day_ms, flow, minutes, native, serving, worker_pool
from tests.helpers import assert_refused, refused, tempdir


JAN, FEB, MAR, APR = (date(2025, month, 1) for month in (1, 2, 3, 4))
LISTED = day_ms(date(2025, 1, 20))  # BBBUSDT's first minute
DELISTED = day_ms(date(2025, 2, 10))  # CCCUSDT's last minute ends here
HOUR = 3_600_000
EIGHT_HOURS = 8 * HOUR


def exchange() -> Exchange:
    """BTCUSDT trades throughout; BBBUSDT lists on 2025-01-20; CCCUSDT stops on 2025-02-10 and has left
    exchangeInfo; USDCUSDT (stablecoin) and BTCDOMUSDT (index) are listed. The March MARK archive lacks
    2025-03-15, which its daily archive holds."""
    found = Exchange(server_time=day_ms(FEB))  # terms observed then: every market day from January's last day reads them
    for symbol in ("BTCUSDT", "BBBUSDT", "USDCUSDT"):
        found.contract(symbol)
    found.contract("BTCDOMUSDT", underlying="INDEX")
    spans = {"BTCUSDT": (day_ms(JAN), day_ms(APR)), "BBBUSDT": (LISTED, day_ms(APR)),
             "CCCUSDT": (day_ms(JAN), DELISTED)}
    for symbol, (low, high) in spans.items():
        for month in (JAN, FEB, MAR):
            start, end = max(low, day_ms(month)), min(high, day_ms(clock.next_month(month)))
            if start >= end:
                continue
            period = f"{month:%Y-%m}"
            found.klines("monthly", "LAST", symbol, period, minutes(start, end))
            mark = minutes(start, end, mark=True)
            if symbol == "BTCUSDT" and month == MAR:
                gap = (day_ms(date(2025, 3, 15)), day_ms(date(2025, 3, 16)))
                found.klines("daily", "MARK", symbol, "2025-03-15", [row for row in mark if gap[0] <= row[0] < gap[1]])
                mark = [row for row in mark if not gap[0] <= row[0] < gap[1]]
            found.klines("monthly", "MARK", symbol, period, mark)
            found.funding_month(symbol, period, [(at + 3, "0.0001") for at in range(start, end, EIGHT_HOURS)])
    return found


def ns(day: date) -> int:
    return day_ms(day) * 1_000_000


class ImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.market = cls.profile = directory(cls.addClassCleanup)
        cls.cache = tempdir(cls.addClassCleanup, prefix="market-cache-")
        cls.exchange = exchange()
        cls.scope = ["BBBUSDT", "BTCDOMUSDT", "BTCUSDT", "CCCUSDT", "USDCUSDT"]
        with serving(cls.exchange):
            cls.results = {month: cls.imported(month) for month in (JAN, FEB, MAR)}
            for month in (JAN, FEB, MAR):
                klines.import_month(cls.profile, month, cls.cache, ["1d"], log=lambda line: None)
        cls.market_days = {month: result["market_day"] for month, result in cls.results.items()}

    @classmethod
    def imported(cls, month: date, scope=None) -> dict:
        return store.import_month(cls.market, month, cls.cache, 1, scope or cls.scope, log=lambda line: None)

    def test_the_first_import_starts_the_market_and_produces_no_universe(self):
        first = self.results[JAN]
        self.assertEqual(first["universe_members"], [])
        self.assertEqual(first["excluded"], {"BTCDOMUSDT": "index", "USDCUSDT": "stablecoin"})
        self.assertEqual(first["rows"], 2 * (31 * 1440 + 12 * 1440 + 31 * 1440))
        assert_refused(self, "MARKET_EMPTY", read.freshness, self.profile, self.market_days[JAN])
        # Each month's last day waits for the next month's members, which these imports leave unwritten.
        self.assertEqual(self.market_days, {month: (clock.next_month(month) - timedelta(days=2)).isoformat()
                                        for month in (JAN, FEB, MAR)})
        root = Path(self.profile["root"])
        self.assertEqual(sorted(path.relative_to(root).as_posix() for path in root.rglob("*.parquet")
                                if not path.relative_to(root).as_posix().startswith(("kline/", "kline_flow/"))),
                         ["bar/2025-01.parquet", "bar/2025-02.parquet", "bar/2025-03.parquet",
                          "funding/2025-01.parquet", "funding/2025-02.parquet", "funding/2025-03.parquet",
                          "instrument.parquet", "universe_month/2025-02.parquet", "universe_month/2025-03.parquet"])
        market = files.open_market(self.profile, "reader")
        self.assertEqual(files.bar_months_through(market), {JAN: FEB, FEB: MAR, MAR: APR})
        terms = {row["symbol"]: row["terms_source"]
                 for batch in files.read_table(market, date(2025, 1, 31).isoformat(), "instrument") for row in batch.to_pylist()}
        self.assertEqual(terms, {"BBBUSDT": "exchange_info", "BTCDOMUSDT": "exchange_info", "BTCUSDT": "exchange_info",
                                 "USDCUSDT": "exchange_info"})  # CCCUSDT, delisted: computed at use
        self.assertEqual(instrument.history(market, "CCCUSDT")[0]["terms_source"], "inferred")

    def test_a_contract_is_listed_from_the_first_day_of_its_run_into_its_first_month(self):
        """#3759: a line's veto years of named contracts start at their listing, not their first universe month."""
        market = files.open_market(self.profile, "reader")
        day = self.market_days[MAR]
        self.assertEqual([coverage.listed_day(market, day, symbol) for symbol in ("BBBUSDT", "CCCUSDT", "USDCUSDT")],
                         [date(2025, 1, 20), JAN, None])

    def test_members_need_thirty_unbroken_days_and_a_delisted_contract_keeps_its_months(self):
        self.assertEqual(self.results[FEB]["universe_members"], ["BTCUSDT", "CCCUSDT"])  # BBBUSDT: 12 days
        self.assertEqual(self.results[MAR]["universe_members"], ["BBBUSDT", "BTCUSDT"])  # CCCUSDT stopped
        market = files.open_market(self.profile, "reader")
        path = universe.membership_path(market, self.market_days[MAR], ns(APR))
        assert_refused(self, "UNIVERSE_NOT_COVERING_WINDOW", universe.membership_path, market, self.market_days[MAR],
                       ns(date(2025, 4, 2)))
        assert_refused(self, "UNIVERSE_EMPTY_AT_DAY", universe.membership_path, market, self.market_days[JAN], ns(FEB))
        assert_refused(self, "MARKET_DAY_UNRESOLVED", universe.membership_path, market, "main", ns(FEB))
        assert_refused(self, "MARKET_DAY_UNRESOLVED", universe.membership_path, market, self.market_days[MAR][:7],
                       ns(FEB))  # a month, no day
        self.assertEqual(universe.membership_path(market, self.market_days[FEB], ns(MAR))["membership"],
                         {"BTCUSDT": [[ns(FEB), ns(MAR)]], "CCCUSDT": [[ns(FEB), ns(MAR)]]})
        self.assertEqual(path["universe_rule"], universe.RULE)
        self.assertEqual(path["membership"], {"BTCUSDT": [[ns(FEB), ns(APR)]], "CCCUSDT": [[ns(FEB), ns(MAR)]],
                                              "BBBUSDT": [[ns(MAR), ns(APR)]]})

    def test_a_month_missing_from_its_monthly_archive_comes_from_the_daily_archive(self):
        third = self.results[MAR]
        self.assertEqual(third["gaps"], {})
        self.assertEqual(third["source_rows"], {"monthly": third["rows"] - 1440, "daily": 1440, "rest": 0})
        self.assertEqual(third["per_symbol"]["BTCUSDT"]["bars"], {"LAST": 31 * 1440, "MARK": 31 * 1440})

    def test_freshness_reads_the_market_day(self):
        fresh = read.freshness(self.profile)
        self.assertEqual(fresh, {"market_day": self.market_days[MAR], "universe_months": ["2025-02", "2025-03"],
                                 "latest_complete_day": date(2025, 3, 30)})
        self.assertEqual(read.freshness(self.profile, self.market_days[FEB])["latest_complete_day"], date(2025, 2, 27))

    def test_months_import_once_and_in_order(self):
        with serving(self.exchange):
            assert_refused(self, "MONTH_EXISTS", self.imported, MAR)
            assert_refused(self, "MONTH_INVALID", self.imported, date(2025, 5, 1))
            assert_refused(self, "MONTH_INVALID", self.imported, date(2099, 1, 1))
            assert_refused(self, "MONTH_INVALID", self.imported, date(2025, 4, 2))
            assert_refused(self, "EMPTY_SYMBOLS", self.imported, APR, scope=["BTCUSDT", "BTCUSDT"])

    def test_coverage_facts_and_their_refusals(self):
        found = coverage.diagnose_coverage(self.profile, None, ["BBBUSDT", "CCCUSDT"], "2025-02-09T00:00:00Z",
                                           "2025-02-11T00:00:00Z", None)
        bbb, ccc = found["coverage"]
        self.assertEqual((bbb["last"]["missing_minutes"], bbb["member_months"]), (0, ["2025-03-01"]))
        self.assertEqual(ccc["last"]["gap_intervals_ms"], [[DELISTED, DELISTED + DAY]])
        self.assertEqual(ccc["listing_delisting"]["data_bounds_proxy"]["last"],
                         {"first_open_ms": day_ms(JAN), "last_open_ms": DELISTED - MINUTE})
        settled = day_ms(date(2025, 2, 9)) + 3
        self.assertEqual(ccc["funding"], {"rows": 3, "first_ms": settled, "last_ms": settled + 2 * EIGHT_HOURS,
                                          "spacing": [{"spacing_ms": EIGHT_HOURS, "from_ms": settled,
                                                       "to_ms": settled + 2 * EIGHT_HOURS}],
                                          "missing_settlements": [], "uncovered_intervals_ms": []})
        self.assertEqual(bbb["quotes"], {"rule": quotes.RULE, "months": [],
                                         "uncovered_intervals_ms": [[day_ms(date(2025, 2, 9)), DELISTED + DAY]]})
        terms = {key: value for key, value in bbb["terms"].items() if key != "observed_at"}
        self.assertEqual(terms, {"terms_source": "exchange_info", "price_increment": "0.01", "size_increment": "0.001",
                                 "min_quantity": "0.001", "max_quantity": "1000", "max_market_quantity": "120",
                                 "min_notional": "5",
                                 "min_price": "0.01", "max_price": "1000000"})
        market = files.open_market(self.profile, "reader")  # the row an export of the market day trades on
        self.assertEqual(bbb["terms"]["observed_at"], instrument.terms(market, found["market_day"], "BBBUSDT")["observed_at"])
        self.assertEqual((ccc["terms"]["terms_source"], ccc["terms"]["min_notional"]), ("inferred", None))
        market_day, empty = self.market_days[MAR], {"ts_open": [], "volume": []}
        assert_refused(self, "INTERVAL_INVALID", coverage.coverage_facts, market_day, "BTCUSDT", 1, 2, empty,
                       empty, [], {}, [])
        assert_refused(self, "MARKET_DAY_UNRESOLVED", coverage.coverage_facts, "head", "BTCUSDT", 0, MINUTE,
                       empty, empty, [], {}, [])
        assert_refused(self, "UNKNOWN_SYMBOL", coverage.diagnose_coverage, self.profile, None, ["ZZZUSDT"],
                       "2025-02-09T00:00:00Z", "2025-02-11T00:00:00Z", None)
        assert_refused(self, "SOURCE_SHAPE", coverage.coverage_facts, market_day, "BTCUSDT", 0, 3 * MINUTE,
                       {"ts_open": [MINUTE, 0], "volume": [1, 1]}, empty, [], {}, [])
        assert_refused(self, "EMPTY_SYMBOLS", coverage.diagnose_coverage, self.profile, None, [],
                       "2025-02-09T00:00:00Z", "2025-02-11T00:00:00Z", None)
        assert_refused(self, "INTERVAL_INVALID", coverage.diagnose_coverage, self.profile, None, ["BTCUSDT"],
                       "2025-02-09T00:00:00", "2025-02-11T00:00:00Z", None)

    def test_coverage_reads_each_bar_file_once_and_folds_the_months_to_the_whole_read(self):
        start, end, symbols = day_ms(date(2025, 1, 15)), day_ms(date(2025, 3, 20)), ["BTCUSDT", "BBBUSDT", "CCCUSDT"]
        source, read_files = files.file_source, []

        def reading(market, entry):
            read_files.append(entry.relative)
            return source(market, entry)
        with patch.object(files, "file_source", reading), \
                patch.object(history, "read_series", side_effect=AssertionError("a read per contract")):
            found = coverage.diagnose_coverage(self.profile, None, symbols, "2025-01-15T00:00:00Z",
                                               "2025-03-20T00:00:00Z", None)
        self.assertEqual(sorted(read_files), ["bar/2025-01.parquet", "bar/2025-01.parquet", "bar/2025-02.parquet",
                                              "bar/2025-03.parquet"])  # and CCCUSDT's first month, for its terms
        market, at = files.open_market(self.profile, "reader"), found["market_day"]
        stored = history.contract_history(market, at, symbols, start)
        for facts in found["coverage"]:
            symbol = facts["symbol"]
            whole = coverage.coverage_facts(
                at, symbol, start, end, history.read_bars(market, at, symbol, "LAST", start, end),
                history.read_bars(market, at, symbol, "MARK", start, end),
                coverage.read_funding(market, at, symbol, start, end), stored[symbol]["edges"],
                [month for month, member in universe.months_of(market, at) if member == symbol])
            self.assertEqual({**{key: facts[key] for key in whole},
                              "funding": {key: facts["funding"][key] for key in whole["funding"]}}, whole)
        self.assertEqual([facts["last"]["gap_intervals_ms"] for facts in found["coverage"]],
                         [[], [[start, LISTED]], [[DELISTED, end]]])

    def test_coverage_of_a_market_day_folds_a_gap_over_a_month_start_and_one_sided_minutes(self):
        low, high, week = day_ms(JAN), day_ms(FEB), 7 * DAY
        traded = [low, low + MINUTE + week, low + MINUTE + 2 * week, high - MINUTE, high + week, high + 2 * week]
        rows_ = [(symbol, kind, at) for symbol, kind, opens in (
            ("AUSDT", "LAST", [low, high - 2 * MINUTE, high + MINUTE, high + 2 * MINUTE]),
            ("AUSDT", "MARK", [low, high - MINUTE, high + MINUTE]), ("BUSDT", "MARK", [high]),
            ("CUSDT", "LAST", [low - MINUTE]), ("EUSDT", "LAST", traded)) for at in opens]

        def batches(reversed_=False):
            for month in (low - MINUTE, low, high):
                inside = [row for row in rows_ if clock.ms_day(row[2]).replace(day=1) == clock.ms_day(month).replace(day=1)]
                yield pa.RecordBatch.from_pylist([{"symbol": symbol, "price_type": kind, "ts_open": at,
                                                   "open": 6 if at < high else 4, "high": 12, "low": 12, "close": 12,
                                                   "volume": int(at == low or symbol == "EUSDT")}
                                                  for symbol, kind, at in (inside[::-1] if reversed_ else inside)],
                                                 schema.BAR.schema)
        root = tempdir(self.addCleanup, prefix="market-coverage-")
        (root / "bar").mkdir()

        def write(reversed_=False):
            for name, batch in zip(("2024-12", "2025-01", "2025-02"), batches(reversed_), strict=True):
                pq.write_table(pa.Table.from_batches([batch]), root / "bar" / f"{name}.parquet", row_group_size=2)
        write()
        market = files.open_market({"root": str(root)}, "reader")
        found = coverage._bar_facts(market, "2025-02-27", ["AUSDT", "BUSDT", "CUSDT", "DUSDT"], low, high + 3 * MINUTE)
        bars, edges = found["AUSDT"]
        facts = bars.facts()
        self.assertEqual(facts["last"], {
            "rows": 4, "first_open_ms": low, "last_open_ms": high + 2 * MINUTE, "missing_minutes": 31 * 1440 - 1,
            "gap_intervals_ms": [[low + MINUTE, high - 2 * MINUTE], [high - MINUTE, high + MINUTE]],
            "zero_volume_minutes": 3})
        self.assertEqual(facts["mark"]["gap_intervals_ms"], [[low + MINUTE, high - MINUTE], [high, high + MINUTE],
                                                            [high + 2 * MINUTE, high + 3 * MINUTE]])
        self.assertEqual(facts["last_mark_unmatched_minutes"], 3)
        self.assertEqual(edges, {"LAST": (low, high + 2 * MINUTE), "MARK": (low, high + MINUTE)})
        self.assertEqual(found["BUSDT"][1], {"LAST": (None, None), "MARK": (high, high)})
        self.assertEqual(found["CUSDT"][1], {"LAST": (low - MINUTE, low - MINUTE), "MARK": (None, None)})
        self.assertEqual(found["DUSDT"][0].facts()["last"]["gap_intervals_ms"], [[low, high + 3 * MINUTE]])
        none = {"rows": 0, "gcd": 0, "gcd_start": 0, "halts": []}
        self.assertEqual(history.contract_history(market, "2025-02-27", ["DUSDT", "BUSDT", "AUSDT"], high), {
            "AUSDT": {"rows": 4, "gcd": 2, "gcd_start": 4, "edges": edges, "halts": [(low + MINUTE, None)]},
            "BUSDT": {**none, "edges": found["BUSDT"][1]}, "DUSDT": {**none, "edges": found["DUSDT"][1]}})
        self.assertEqual(history.trade_halts(market, "2025-02-27", ["CUSDT", "EUSDT"]), {"EUSDT": [
            (low + MINUTE, low + MINUTE + week), (low + 2 * MINUTE + 2 * week, high - MINUTE), (high, high + week),
            (high + 2 * week + MINUTE, None)]})  # a minute less than a week between two trades is none
        write(reversed_=True)  # no such file is written (files.write_file): the series of one are not single runs
        assert_refused(self, "SERIES_UNSORTED", coverage._bar_facts, market, "2025-02-27", ["AUSDT", "BUSDT"], low, high + MINUTE)

    def test_daily_returns_of_btc_and_the_equal_weight_universe(self):
        decoded = []
        iter_batches = pq.ParquetFile.iter_batches

        def spy(reader, *args, **kwargs):
            for batch in iter_batches(reader, *args, **kwargs):
                decoded.append(batch.schema.names)
                yield batch

        with patch.object(pq.ParquetFile, "iter_batches", spy):
            found = read.daily_returns(self.profile, self.market_days[MAR], universe.RULE,
                                       datetime(2025, 3, 2, tzinfo=UTC), datetime(2025, 3, 4, tzinfo=UTC))
        # the closes decode only the columns they use, not a bar's open, high, low and volume (#4279)
        self.assertTrue(decoded)
        self.assertTrue(all(names == ["symbol", "price_type", "ts_open", "close"] for names in decoded), decoded)
        self.assertEqual(found["days"], ["2025-03-02", "2025-03-03"])
        self.assertEqual(found["btc"], found["basket"])  # both members walk the same prices
        # The same window at another market day reads no bar again (#6458); a replaced file is read again.
        day = (date.fromisoformat(self.market_days[MAR]) - timedelta(days=1)).isoformat()
        window = (datetime(2025, 3, 2, tzinfo=UTC), datetime(2025, 3, 4, tzinfo=UTC))
        decoded.clear()
        with patch.object(pq.ParquetFile, "iter_batches", spy):
            again = read.daily_returns(self.profile, day, universe.RULE, *window)
            self.assertEqual((again, decoded), ({**found, "market_day": day}, []))
            os.utime(files.open_market(self.profile, "reader").root / "bar" / "2025-03.parquet")
            self.assertEqual(read.daily_returns(self.profile, day, universe.RULE, *window), again)
            self.assertTrue(decoded)
        assert_refused(self, "MARKET_RETURNS_WINDOW", read.daily_returns, self.profile, self.market_days[MAR],
                       universe.RULE, datetime(2025, 3, 2, 5, tzinfo=UTC), datetime(2025, 3, 2, 9, tzinfo=UTC))
        assert_refused(self, "RULE_VERSION_MISMATCH", read.daily_returns, self.profile, self.market_days[MAR],
                       "other-v1", datetime(2025, 3, 2, tzinfo=UTC), datetime(2025, 3, 4, tzinfo=UTC))

    def test_a_killed_replay_leaves_no_fresh_export_or_membership_directory(self):
        """#5902: a SIGKILL of the process group (a host's Stop) runs no `finally`; the guards remove both."""
        temporary = tempdir(self.addCleanup, prefix="tmpdir-")
        window = {"start": ns(FEB), "trade_start": ns(FEB), "end": ns(date(2025, 2, 10))}
        script = ("import json, sys, time; from registration import inputs; "
                  "made = inputs.market_inputs({**json.loads(sys.argv[1]), 'name': 'market'}, sys.argv[2], "
                  "json.loads(sys.argv[3]), {'symbols': ['BTCUSDT']}, None, True, None, klines=tuple); "
                  "print(json.dumps([str(made['root']), str(made['membership_file'].parent)]), flush=True); "
                  "time.sleep(600)")
        child = subprocess.Popen([sys.executable, "-c", script, json.dumps(self.profile), self.market_days[MAR],
                                  json.dumps(window)], cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE,
                                 env={**os.environ, "TMPDIR": str(temporary)}, start_new_session=True)
        self.addCleanup(lambda: child.poll() is None and child.kill())
        made = [Path(path) for path in json.loads(child.stdout.readline())]
        child.stdout.close()
        self.assertEqual([path.name.split("-")[0] for path in made], ["market", "registration"])
        self.assertTrue(all(path.is_dir() and path.parent == temporary for path in made))
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=30)
        deadline = time.monotonic() + 20
        while any(path.exists() for path in made) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual([path for path in made if path.exists()], [])

    def test_stored_bars_are_the_exporters_reads_at_the_pinned_market_day_with_their_catalog_times(self):
        market_day, day = self.market_days[MAR], day_ms(date(2025, 3, 2))
        found = read.stored_bars(self.profile, market_day, "BTCUSDT", "MARK", "1m", "2025-03-02T00:00:00Z",
                                 "2025-03-02T00:05:00Z", 3)
        price = f"{100 + (day // MINUTE) % 997 / 100:.2f}345678"
        self.assertEqual((found["market_day"], found["bars"]["count"], found["next_start"]),
                         (market_day, 3, "2025-03-02T00:03:00Z"))
        self.assertEqual(found["bars"]["rows"][0], [day, day + MINUTE - 1, price, price, price, price, "0.0000"])
        whole = read.stored_bars(self.profile, market_day, "BTCUSDT", "LAST", "1m", "2025-03-02T00:00:00Z",
                                 "2025-03-03T00:00:00Z", None)
        market = files.open_market(self.profile, "reader")
        minutes_ = history.read_bars(market, market_day, "BTCUSDT", "LAST", day, day + DAY)
        daily = klines.stored(market, market_day, "BTCUSDT", day + DAY)["1d"]
        self.assertEqual(([row[0] for row in whole["bars"]["rows"]], whole["next_start"]),
                         (minutes_["ts_open"].tolist(), None))
        self.assertEqual(whole["funding"]["rows"], [[day + 3 + EIGHT_HOURS * k, "0.0001"] for k in range(3)])
        with patch.object(coverage, "read_funding", side_effect=AssertionError("CF-24: bars alone read no funding")):
            bars = read.stored_bars(self.profile, market_day, "BTCUSDT", "LAST", "1m", "2025-03-02T00:00:00Z",
                                    "2025-03-03T00:00:00Z", None, funding=False)
        self.assertEqual((bars["bars"], "funding" in bars), (whole["bars"], False))
        days = read.stored_bars(self.profile, market_day, "BTCUSDT", "LAST", "1d", "2025-03-01T00:00:00Z",
                                "2025-03-03T00:00:00Z", None)
        self.assertEqual([[row[0], row[1], row[5]] for row in days["bars"]["rows"]],
                         [[opened, opened + DAY - 1, f"{close / 10**series.PRICE_SCALE:.8f}"]
                          for opened, close in zip(daily["ts_open"][-2:].tolist(), daily["close"][-2:].tolist(), strict=True)],
                         "Binance's own daily LAST klines, each stamped on its close")
        first = int(daily["ts_open"][0])  # #5124: a page before the first kline is empty and names the next one
        early = read.stored_bars(self.profile, market_day, "BTCUSDT", "LAST", "1d", read._iso(first - 5 * DAY),
                                 read._iso(first + DAY), 2)
        self.assertEqual((early["bars"]["count"], early["next_start"]), (0, read._iso(first - 3 * DAY)))
        earlier = read.stored_bars(self.profile, self.market_days[FEB], "BTCUSDT", "LAST", "1m", "2025-03-02T00:00:00Z",
                                   "2025-03-02T00:05:00Z", None)
        self.assertEqual((earlier["bars"]["count"], earlier["funding"]["count"]), (0, 0))
        window = ("2025-03-02T00:00:00Z", "2025-03-03T00:00:00Z")
        assert_refused(self, "INTERVAL_INVALID", read.stored_bars, self.profile, market_day, "BTCUSDT", "LAST", "1d",
                       "2025-03-02T06:00:00Z", window[1], None)
        assert_refused(self, "INTERVAL_INVALID", read.stored_bars, self.profile, market_day, "BTCUSDT", "MARK", "1d",
                       *window, None)
        assert_refused(self, "UNKNOWN_SYMBOL", read.stored_bars, self.profile, market_day, "ZZZUSDT", "LAST", "1m",
                       *window, None)
        assert_refused(self, "MARKET_DAY_UNRESOLVED", read.stored_bars, self.profile, "no-such-ref", "BTCUSDT", "LAST",
                       "1m", *window, None)

    def test_an_export_is_renamed_into_place_whole_so_a_failure_or_a_second_writer_keeps_what_is_there(self):
        start, end = ns(MAR), ns(date(2025, 3, 2))
        root = tempdir(self.addCleanup, prefix="market-export-test-")
        job = {"profile": self.profile, "market_day": self.market_days[MAR], "symbol": "BTCUSDT", "start_ns": start,
               "end_ns": end, "path": str(root / "market_day" / "key" / "BTCUSDT"), "tracks": ()}
        target = Path(job["path"])
        first = export.export_episode(job)
        held = {path.relative_to(target): path.read_bytes() for path in target.rglob("*") if path.is_file()}
        failing = patch.object(writers, "write_funding", side_effect=RuntimeError("disk full"))
        with failing, self.assertRaises(RuntimeError):
            export.export_episode(job)
        self.assertEqual({path.relative_to(target): path.read_bytes() for path in target.rglob("*") if path.is_file()},
                         held, "a failed export leaves the directory it would have replaced")
        write_funding = writers.write_funding

        def meanwhile(*args):  # a second process of the same key, which found no receipt a moment before
            self.assertEqual(export.complete(target), first, "the first writer's export stays readable")
            return write_funding(*args)

        with patch.object(writers, "write_funding", side_effect=meanwhile):
            self.assertEqual(export.export_episode(job), first)
        self.assertEqual(sorted(path.name for path in (root / "market_day").iterdir()), ["key"], "no work directory is left")
        self.assertEqual([path.name for path in (root / "market_day" / "key").iterdir()], ["BTCUSDT"])

    def test_an_export_whose_workers_were_killed_leaves_nothing_of_theirs(self):
        root = tempdir(self.addCleanup, prefix="market-export-test-")

        class Killed(ThreadPoolExecutor):  # a killed worker runs no finally: it leaves its work directory
            def map(self, job, jobs):
                if job is not export.export_episode:
                    return super().map(job, jobs)
                for item in jobs:
                    (Path(item["work"]) / "left" / "data").mkdir(parents=True)
                raise refuse("WORKERS_LOST", "killed")
        # In a container of 4 GiB (the MCP service's default): beside HELD_MEMORY its room holds two workers of an
        # export with quotes, and the export gives them back when it ends (#6182; sized from the whole limit, one).
        cgroup, given = tempdir(self.addCleanup, prefix="cgroup-"), []
        (cgroup / "memory.max").write_text(f"{4 * 2**30}\n")
        with patch.object(export.pools, "worker_pool", lambda workers, computes: given.append(workers) or Killed(workers)), \
                patch.object(export.pools, "CGROUP", cgroup), patch.object(export.pools, "ROOM", cgroup, create=True), \
                patch.object(export, "CPU_LIMIT", cgroup / "cpu.max"), patch.dict(os.environ), \
                patch.object(export.os, "process_cpu_count", return_value=16):
            os.environ.pop("TRADE_LOCKS", None)
            assert_refused(self, "WORKERS_LOST", export.export_catalogs, self.profile, self.market_days[MAR],
                           ["BTCUSDT"], ns(MAR), ns(date(2025, 3, 2)), root=root, tracks=("quote",))
        self.assertEqual([path.name for path in root.rglob("*") if path.is_dir() and path.parent != root],
                         [f"history-x{export.exporter_sha256()[:16]}-f"])  # what its bar files gave is kept
        self.assertEqual((given, list(cgroup.glob("room-*"))), ([2], []))

    def test_a_contract_is_exported_once_for_every_set_and_another_window_reads_only_its_own_bar_files(self):
        start, end, day = ns(FEB), ns(date(2025, 2, 15)), self.market_days[MAR]
        root = tempdir(self.addCleanup, prefix="market-export-test-")

        def held(done: dict, symbol: str) -> dict:
            return {path.relative_to(done["root"]).as_posix(): path.read_bytes()
                    for path in (Path(done["root"]) / symbol).rglob("*") if path.is_file()}
        pair = export.export_catalogs(self.profile, day, ["CCCUSDT", "BTCUSDT"], start, end, root=root)
        with patch.object(history, "contract_history", side_effect=AssertionError("exported again in another set")):
            one = export.export_catalogs(self.profile, day, ["BTCUSDT"], start, end, root=root)
        self.assertEqual((one["cached"], one["root"] != pair["root"], held(one, "BTCUSDT")),
                         (1, True, held(pair, "BTCUSDT")))
        (Path(pair["root"]) / "BTCUSDT" / "export.json").unlink()  # a partial folder in a window is replaced
        self.assertEqual(held(export.export_catalogs(self.profile, day, ["CCCUSDT", "BTCUSDT"], start, end, root=root),
                              "BTCUSDT"), held(one, "BTCUSDT"))
        read, batches = [], files.file_batches

        def reading(data, table, *args, **kwargs):
            read.append(table)
            return batches(data, table, *args, **kwargs)
        with patch.object(files, "file_batches", reading), \
                patch.object(export.pools, "worker_pool", lambda workers, computes: ThreadPoolExecutor(workers)):
            moved = export.export_catalogs(self.profile, day, ["BTCUSDT"], start, ns(date(2025, 2, 10)), root=root)
        fresh = export.export_catalogs(self.profile, day, ["BTCUSDT"], start, ns(date(2025, 2, 10)), fresh=True,
                                       root=root / "fresh")
        self.assertEqual((read.count(schema.BAR), moved["receipts"], held(moved, "BTCUSDT")),
                         (1, fresh["receipts"], held(fresh, "BTCUSDT")))  # February's file; the others' facts are kept

    def test_a_cached_export_reads_no_bar_file_and_one_missed_reads_each_once(self):
        start, end, day, scope = ns(FEB), ns(date(2025, 2, 15)), self.market_days[MAR], ["CCCUSDT", "BTCUSDT"]
        root = tempdir(self.addCleanup, prefix="market-export-test-")
        done = export.export_catalogs(self.profile, day, scope, start, end, root=root)
        self.assertIsNotNone(done["receipts"]["CCCUSDT"]["pieces"][0]["episode"])
        with patch.object(history, "contract_history", side_effect=AssertionError("bars read on a cache hit")), \
                patch.object(universe, "months_of", side_effect=AssertionError("members read on a cache hit")):
            again = export.export_catalogs(self.profile, day, scope, start, end, root=root)
            self.assertEqual((again["cached"], again["receipts"]), (2, done["receipts"]))
        market = files.open_market(self.profile, "reader")
        job = {"profile": self.profile, "market_day": day, "symbol": "BTCUSDT", "start_ns": start, "end_ns": end,
               "path": str(root / "one" / "BTCUSDT"), "tracks": (), "months": [FEB, MAR],
               "history": history.contract_history(market, day, ["BTCUSDT"], start // 10**6)["BTCUSDT"]}
        read, batches = [], files.file_batches

        def reading(data, table, *args, **kwargs):
            read.append(table)
            return batches(data, table, *args, **kwargs)
        with patch.object(files, "file_batches", reading):
            self.assertEqual(export.export_episode(job), done["receipts"]["BTCUSDT"])
        self.assertEqual((read.count(schema.BAR), read.count(schema.UNIVERSE_MONTH)), (1, 0))
        # A whole export reads each bar file once for all its contracts, their window's bars included; the same files
        # and receipts come of it as of a contract exported alone.
        read.clear()
        with patch.object(files, "file_batches", reading), patch.object(export.pools, "worker_pool", lambda workers, computes: ThreadPoolExecutor(workers)):
            whole = export.export_catalogs(self.profile, day, scope, start, end, root=root / "whole")
        stored = len(list(files.entries(market, "bar", None, 0, files.day_end("bar", day))))
        self.assertEqual((read.count(schema.BAR), whole["receipts"]),  # and one for CCCUSDT's terms (instrument.inferred)
                         (stored + 1, done["receipts"]))
        self.assertEqual(*({path.relative_to(base).as_posix(): path.read_bytes() for path in base.rglob("*")
                            if path.is_file()} for base in (Path(done["root"]), Path(whole["root"]))))

    def test_the_cache_key_covers_every_universe_month_the_market_day_reads(self):
        root = tempdir(self.addCleanup, prefix="market-export-key-")
        (root / "universe_month").mkdir()
        market = files.open_market({"root": str(root)}, "reader")

        def key() -> str:
            return export.files_read(market, "2025-03-31", ["BTCUSDT"], day_ms(FEB), ())
        empty = key()
        (root / "universe_month" / "2025-05.parquet").touch()  # after the market day's next day
        self.assertEqual(key(), empty)
        for month in ("2025-01", "2025-04"):  # before the window's end, and the month of the market day's next day
            with self.subTest(month=month):
                before = key()
                (root / "universe_month" / f"{month}.parquet").touch()
                self.assertNotEqual(key(), before)

    def test_the_cache_key_covers_whole_bar_months_after_the_window_but_not_the_one_the_market_day_is_inside(self):
        root = tempdir(self.addCleanup, prefix="market-export-key-")
        (root / "bar").mkdir()
        market = files.open_market({"root": str(root)}, "reader")
        for month in ("2025-01", "2025-02", "2025-03", "2025-04"):
            (root / "bar" / f"{month}.parquet").touch()

        def changed(month: str, market_day: str, end: date) -> bool:
            before = export.files_read(market, market_day, ["BTCUSDT"], day_ms(end), ())
            path = root / "bar" / f"{month}.parquet"
            path.write_bytes(path.read_bytes() + b".")
            return export.files_read(market, market_day, ["BTCUSDT"], day_ms(end), ()) != before
        for expected, *case in ((True, "2025-01", "2025-03-20", FEB), (True, "2025-02", "2025-03-20", FEB),
                                (False, "2025-03", "2025-03-20", FEB), (True, "2025-03", "2025-03-31", FEB),
                                (True, "2025-03", "2025-03-20", date(2025, 3, 2)), (False, "2025-04", "2025-03-31", FEB)):
            with self.subTest(case=case):
                self.assertEqual(changed(*case), expected)

    def test_an_export_loads_whole_into_the_engine_stream(self):
        from engine import report, run
        from engine.load import read_market
        start, end = ns(MAR), ns(date(2025, 3, 3))
        root = tempdir(self.addCleanup, prefix="market-export-test-")
        done = export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, root=root)
        receipt = done["receipts"]["BTCUSDT"]
        piece, = receipt["pieces"]
        self.assertEqual(piece["counts"], {"last": 2880, "mark": 2880, "quote": 0, "funding": 6,
                                           "instrument_close": 0, "instrument_status": 0})
        self.assertEqual((piece["instrument_id"], piece["catalog_dir"], piece["price_precision"],
                          piece["mark_precision"], receipt["timeframe"]), ("BTCUSDT-PERP.BINANCE", "", 2, 8, "1m"))
        self.assertEqual(receipt["coverage"]["member_months"], ["2025-02-01", "2025-03-01"])
        funding = receipt["coverage"]["funding"]
        self.assertEqual(funding, {"rows": 6, "first_ms": day_ms(MAR) + 3, "last_ms": day_ms(MAR) + 5 * EIGHT_HOURS + 3},
                         "the stored receipt counts the settlements; their times stay in the pinned market day")
        again = export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, root=root)
        self.assertEqual((again["exported"], again["cached"]), (0, 1))
        with patch.object(export, "exporter_sha256", lambda: "f" * 64):  # another exporter never reuses it
            self.assertEqual(export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, root=root)["exported"], 1)
        stored = Path(self.profile["root"]) / "bar" / "2025-03.parquet"
        moment = stored.stat().st_mtime_ns
        self.addCleanup(os.utime, stored, ns=(moment, moment))
        os.utime(stored, ns=(moment + 1, moment + 1))  # a file read changed since: filling a month changes what a market day holds
        self.assertEqual(export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, root=root)["exported"], 1)
        os.utime(stored, ns=(moment, moment))
        from nautilus_trader.persistence import ParquetDataCatalog
        market = files.open_market(self.profile, "reader")  # Binance's daily klines closed by the window's end
        stored = klines.stored(market, self.market_days[MAR], "BTCUSDT", end // 10**6)["1d"]
        days = ParquetDataCatalog(done["root"] + "/BTCUSDT").query_bars(["BTCUSDT-PERP.BINANCE-1-DAY-LAST-EXTERNAL"])
        self.assertEqual([bar.ts_event for bar in days], [(opened + DAY - 1) * 10**6 for opened in stored["ts_open"]])
        self.assertEqual((len(days), days[-1].close.as_double()), (61, stored["close"][-1] / 10**series.PRICE_SCALE))
        rows = read_market(Path(done["root"]), ["BTCUSDT"], self.market_days[MAR], start, end)
        streamed = list(run.market_events(rows, start, end))
        self.assertEqual(len(streamed), 2880 + 2880 + 6)  # the klines are not streamed
        self.assertEqual([type(event).__name__ for event in streamed].count("FundingRateUpdate"), 6)
        first_mark = next(event for event in streamed if type(event).__name__ == "MarkPriceUpdate")
        self.assertEqual(str(first_mark.value), f"{100 + (day_ms(MAR) // MINUTE) % 997 / 100:.2f}345678")
        self.assertEqual(report.mark_timestamps(rows), 2880)
        split = tempdir(self.addCleanup, prefix="market-export-test-") / "split"
        shutil.copytree(done["root"], split)
        import pyarrow.parquet as parquet
        for path in [*split.glob("*/data/bars/*-1-MINUTE-*/*.parquet"), *split.glob("*/data/mark_prices/*/*.parquet")]:
            whole = parquet.read_table(path)  # each stream in three Catalog files, all in one window
            path.unlink()
            for offset in range(0, whole.num_rows, 1000):
                parquet.write_table(whole.slice(offset, 1000), path.with_name(f"{offset}.parquet"))
        rows = read_market(split, ["BTCUSDT"], self.market_days[MAR], start, end)
        self.assertEqual([repr(event) for event in run.market_events(rows, start, end)],
                         [repr(event) for event in streamed])
        # A run's lost minutes (#6622): its replay's bars go without them; its marks and its klines do not.
        def bars_of(events):
            return {event.ts_event: event for event in events if type(event).__name__ == "Bar"}
        closes = list(bars_of(streamed))
        first, second = closes[5], closes[-1]
        without = export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, fresh=True, split_halts=False,
                                         bars={"BTCUSDT": {first: None, second: None}})
        self.addCleanup(shutil.rmtree, without["root"], True)
        piece, = without["receipts"]["BTCUSDT"]["pieces"]
        self.assertEqual((piece["missing_minutes"], piece["last_bar_ns"]), (2, second))  # the audit's end of the data
        rows = read_market(Path(without["root"]), ["BTCUSDT"], self.market_days[MAR], start, end)
        self.assertEqual([repr(event) for event in run.market_events(rows, start, end)],
                         [repr(event) for event in streamed
                          if type(event).__name__ != "Bar" or event.ts_event not in (first, second)])
        # One it received late (#6875) comes then, and the one behind it no sooner.
        came = first + 90 * 10**9
        waited = export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, fresh=True, split_halts=False,
                                        bars={"BTCUSDT": {first: {"came": came}}})
        self.addCleanup(shutil.rmtree, waited["root"], True)
        rows = read_market(Path(waited["root"]), ["BTCUSDT"], self.market_days[MAR], start, end)
        theirs = bars_of(run.market_events(rows, start, end))
        self.assertEqual({at: bar.ts_init for at, bar in theirs.items() if bar.ts_init != at}, {first: came, closes[6]: came})
        self.assertEqual((list(theirs), theirs[first].close), (closes, bars_of(streamed)[first].close))
        # A minute it received with other values (#6813) takes those of its fields alone.
        other = export.export_catalogs(self.profile, None, ["BTCUSDT"], start, end, fresh=True, split_halts=False,
                                       bars={"BTCUSDT": {first: {"close": str(bars_of(streamed)[first].close.as_decimal()), "volume": "7"}}})
        self.addCleanup(shutil.rmtree, other["root"], True)
        rows = read_market(Path(other["root"]), ["BTCUSDT"], self.market_days[MAR], start, end)
        theirs, ours = bars_of(run.market_events(rows, start, end)), bars_of(streamed)
        self.assertEqual({at for at in ours if repr(theirs[at]) != repr(ours[at])}, {first})
        self.assertEqual((theirs[first].close, theirs[first].open, theirs[first].volume.as_decimal()), (ours[first].close, ours[first].open, 7))
        assert_refused(self, "EPISODE_SHAPE", export.export_catalogs, self.profile, None, ["BTCUSDT"], start, end,
                       split_halts=False, root=root, bars={"BTCUSDT": {first: None}})  # never a cached export
        self.assertRaises(Refusal, export.export_catalogs, self.profile, None, ["BTCUSDT"], start + 1, end)
        for code, args in (("INTERVAL_INVALID", (["BTCUSDT"], end, start)), ("EMPTY_SYMBOLS", (["BTCUSDT", "BTCUSDT"], start,
                                                                                                end))):
            with self.subTest(code=code):
                assert_refused(self, code, export.export_catalogs, self.profile, None, *args)
        assert_refused(self, "MARKET_DAY_UNRESOLVED", export.export_catalogs, self.profile, "no-such-ref", ["BTCUSDT"],
                       start, end)
        assert_refused(self, "UNKNOWN_SYMBOL", export.export_catalogs, self.profile, None, ["ZZZUSDT"], start, end,
                       fresh=True, root=root)
        escape = Path(root).parent / f"{Path(root).name}-escape"
        self.addCleanup(shutil.rmtree, escape, True)
        for name in (f"../../../{escape.name}/BTCUSDT", "BTC/USDT"):  # #3977: a name is no path
            with self.subTest(name=name):
                assert_refused(self, "SYMBOL_SHAPE", export.export_catalogs, self.profile, None, [name], start, end,
                               root=root)
        self.assertFalse(escape.exists())

    def test_a_lifecycle_episode_becomes_a_numbered_native_contract_with_its_events(self):
        from engine import run
        from engine.load import read_market
        iid = "CCCUSDT-E1-PERP.BINANCE"

        def status(action, at):
            return {"type": "InstrumentStatus", "instrument_id": iid, "action": action, "ts_event": at, "ts_init": at,
                    "reason": "delisting", "trading_event": None, "is_trading": None, "is_quoting": None,
                    "is_short_sell_restricted": None}
        closed = DELISTED * 1_000_000
        body = {"format": lifecycle.FORMAT, "market_day": self.market_days[MAR], "episodes": [
            {"symbol": "CCCUSDT", "instrument_id": iid, "start_ns": 0, "sources": ["notice.txt"],
             "events": [status("PRE_CLOSE", closed - 3_600_000_000_000), status("CLOSE", closed),
                        {"type": "InstrumentClose", "instrument_id": iid, "close_price": "100.01",
                         "close_type": "CONTRACT_EXPIRED", "ts_event": closed, "ts_init": closed}]}]}
        files = {"lifecycle.json": json.dumps(body).encode(), "notice.txt": b"the exchange notice"}
        episodes = lifecycle.validate_lifecycle(body, self.market_days[MAR], files)
        start, end = ns(FEB), ns(date(2025, 2, 15))
        done = export.export_catalogs(self.profile, self.market_days[MAR], ["CCCUSDT"], start, end, episodes, files,
                                      fresh=True)
        self.addCleanup(shutil.rmtree, done["root"], True)
        piece, = done["receipts"]["CCCUSDT"]["pieces"]
        self.assertEqual((piece["index"], piece["catalog_dir"], piece["instrument_id"]), (1, "episode-1", iid))
        self.assertEqual({key: piece["counts"][key] for key in ("last", "mark", "funding", "instrument_close",
                                                                "instrument_status")},
                         {"last": 9 * 1440, "mark": 9 * 1440, "funding": 27, "instrument_close": 1,
                          "instrument_status": 2})
        self.assertEqual(piece["missing_minutes"], 0)
        self.assertEqual((Path(done["root"]) / "lifecycle-evidence" / "notice.txt").read_bytes(), b"the exchange notice")
        rows = read_market(Path(done["root"]), ["CCCUSDT"], self.market_days[MAR], start, end)
        self.assertEqual((rows[0]["coin"], rows[0]["strategy_id"]), ("CCC_E1", "R1-CCC_E1"))
        tail = [(type(event).__name__, getattr(event, "action", None) and event.action.name)
                for event in list(run.market_events(rows, start, end))[-2:]]
        self.assertEqual(tail, [("InstrumentStatus", "CLOSE"), ("InstrumentClose", None)])
        # Cached, a listed contract is kept by its own episodes: a set with it gives the same files, a later export
        # of it alone under the same bundle exports nothing, and one without the bundle exports it anew.
        cache = tempdir(self.addCleanup, prefix="market-export-test-")
        both, alone, bare = (export.export_catalogs(self.profile, self.market_days[MAR], *scope, root=cache) for scope in (
            (["CCCUSDT", "BTCUSDT"], start, end, episodes, files), (["CCCUSDT"], start, end, episodes, files),
            (["CCCUSDT"], start, end)))
        self.assertEqual([found["exported"] for found in (both, alone, bare)], [2, 0, 1])
        self.assertEqual(*({path.relative_to(found["root"]).as_posix(): path.read_bytes()
                            for path in (Path(found["root"]) / "CCCUSDT").rglob("*") if path.is_file()}
                           for found in (done, alone)))
        relisted = {**body["episodes"][0], "instrument_id": "CCCUSDT-E2-PERP.BINANCE", "events": []}
        for wrong in ({**body, "market_day": self.market_days[FEB]},
                      {**body, "episodes": [{**body["episodes"][0], "sources": ["absent.txt"]}]},
                      {**body, "episodes": [{**body["episodes"][0], "events": body["episodes"][0]["events"][2:]}]},
                      {**body, "episodes": [{**body["episodes"][0], "events": [status("CLOSE", 0)]}, relisted]},
                      {**body, "episodes": [*body["episodes"], {**relisted, "start_ns": "100"}]},
                      {**body, "episodes": [*body["episodes"], "CCCUSDT"]}):
            with self.subTest(wrong=wrong):
                assert_refused(self, "LIFECYCLE_INPUT", lifecycle.validate_lifecycle, wrong, self.market_days[MAR],
                               files)
        off_grid = {**body, "episodes": [{**body["episodes"][0], "events": [
            *body["episodes"][0]["events"][:2], {**body["episodes"][0]["events"][2], "close_price": "100.015"}]}]}
        root = tempdir(self.addCleanup, prefix="market-export-test-")
        assert_refused(self, "LIFECYCLE_INPUT", export.export_catalogs, self.profile, self.market_days[MAR],
                       ["CCCUSDT"], start, end, lifecycle.validate_lifecycle(off_grid, self.market_days[MAR], files),
                       files, True, root)
        self.assertEqual(list(root.iterdir()), [])  # the failed fresh export left nothing behind
        cache = tempdir(self.addCleanup, prefix="market-export-test-")
        derived = export.export_catalogs(self.profile, self.market_days[MAR], ["CCCUSDT"], start, end, root=cache)
        listed = export.export_catalogs(self.profile, self.market_days[MAR], ["CCCUSDT"], start, end, episodes,
                                        root=cache)
        self.assertEqual((listed["cached"], listed["receipts"]["CCCUSDT"]["pieces"][0]["instrument_id"]), (0, iid),
                         "an export of other episodes is no cache hit of the derived one")
        self.assertNotEqual(listed["root"], derived["root"])

    def test_a_contract_whose_trades_stopped_ends_there_without_a_bundle(self):
        from engine import run
        from engine.load import derived_instruments, read_market
        day, iid = self.market_days[MAR], "CCCUSDT-PERP.BINANCE"
        start, end = ns(FEB), ns(date(2025, 2, 15))
        done = export.export_catalogs(self.profile, day, ["CCCUSDT", "BTCUSDT"], start, end, fresh=True)
        self.addCleanup(shutil.rmtree, done["root"], True)
        piece, = done["receipts"]["CCCUSDT"]["pieces"]
        self.assertEqual((piece["index"], piece["catalog_dir"], piece["instrument_id"]), (None, "", iid))
        self.assertEqual(piece["episode"], lifecycle.derived_episode("CCCUSDT", iid, DELISTED * 1_000_000))
        self.assertEqual((piece["counts"]["instrument_status"], piece["counts"]["instrument_close"],
                          piece["last_bar_ns"]), (1, 0, DELISTED * 1_000_000 - 1_000_000))
        self.assertEqual(derived_instruments([piece]), {iid})
        self.assertIsNone(done["receipts"]["BTCUSDT"]["pieces"][0]["episode"])  # it trades on
        rows = read_market(Path(done["root"]), ["CCCUSDT"], day, start, end)
        last = list(run.market_events(rows, start, end))[-1]
        self.assertEqual((type(last).__name__, last.action.name, last.ts_event),
                         ("InstrumentStatus", "CLOSE", DELISTED * 1_000_000))
        # The stop is a halt that lasts to the market day's end; a window that ends by it gets no termination, one
        # after it gets the termination and no bar.
        self.assertEqual(history.trade_halts(files.open_market(self.profile, "reader"), day, ["CCCUSDT"]),
                         {"CCCUSDT": [(DELISTED, None)]})
        by_stop = export.export_catalogs(self.profile, day, ["CCCUSDT"], start, DELISTED * 1_000_000, fresh=True)
        self.addCleanup(shutil.rmtree, by_stop["root"], True)
        self.assertIsNone(by_stop["receipts"]["CCCUSDT"]["pieces"][0]["episode"])
        after = export.export_catalogs(self.profile, day, ["CCCUSDT"], ns(date(2025, 2, 20)), ns(date(2025, 2, 25)),
                                       fresh=True)
        self.addCleanup(shutil.rmtree, after["root"], True)
        piece, = after["receipts"]["CCCUSDT"]["pieces"]
        self.assertEqual((piece["last_bar_ns"], piece["counts"]["last"], piece["counts"]["instrument_status"]),
                         (None, 0, 0))
        self.assertEqual(derived_instruments([piece]), {iid})
        self.assertEqual(derived_instruments([{**piece, "episode": {**piece["episode"], "sources": ["notice.txt"]}}]), set())

    def test_a_contract_its_paper_run_settled_ends_at_that_price_and_time_in_the_comparisons_replay(self):
        """#6390: the engine closes the position at exactly the inferred price, between two ticks and on one, and the
        audit's reading takes that price only from the settlements the export's identity names."""
        from engine import run
        from engine.config import parse_window
        from engine.load import derived_instruments, lifecycle_events, load_strategy, read_market
        day, iid, start, end = self.market_days[MAR], "CCCUSDT-PERP.BINANCE", ns(date(2025, 2, 9)), ns(date(2025, 2, 12))
        source = tempdir(self.addCleanup, prefix="settled-source-") / "strategy.py"
        source.write_text(HOLDER)
        loaded = load_strategy(source, "Holder", hashlib.sha256(source.read_bytes()).hexdigest())
        window = parse_window(utc_text(start), utc_text(start), utc_text(end))
        before = (DELISTED - 60 * MINUTE) * 1_000_000
        # Minutes stored after the settlement end with it; the last case settles where the stored ones end.
        for price, at in (("123.4567891", before), ("123", before), ("123.4567891", DELISTED * 1_000_000)):
            with self.subTest(price=price, at=at):
                settled = {"CCCUSDT": (at, price)}
                done = export.export_catalogs(self.profile, day, ["CCCUSDT", "BTCUSDT"], start, end, fresh=True,
                                              split_halts=False, settlements=settled)
                self.addCleanup(shutil.rmtree, done["root"], True)
                piece, = done["receipts"]["CCCUSDT"]["pieces"]
                self.assertEqual((piece["instrument_id"], piece["last_bar_ns"]), (iid, at - 1_000_000))
                self.assertEqual([derived_instruments([piece], named) for named in (
                    settled, None, {}, {"CCCUSDT": (at, "124")}, {"CCCUSDT": (at + 1, price)}, {"BTCUSDT": (at, price)})],
                                 [{iid}, *[set()] * 5])
                output = tempdir(self.addCleanup, prefix="settled-replay-")
                rows = read_market(Path(done["root"]), ["CCCUSDT", "BTCUSDT"], day, start, end)
                finished, _, _ = run.replay(rows, window, loaded, {name: ((0, 10**20),) for name in ("CCCUSDT", "BTCUSDT")}, output)
                try:
                    ended = [order for order in finished.cache.orders() if str(order.instrument_id) == iid]
                    fills = [(event.last_px.as_decimal(), event.ts_event) for order in ended for event in order.events()
                             if type(event).__name__ == "OrderFilled" and order.is_reduce_only]
                    self.assertEqual(fills, [(Decimal(price), at)])
                    self.assertEqual({order.status.name for order in ended}, {"FILLED", "CANCELED"})
                    self.assertEqual([str(item.instrument_id) for item in finished.cache.positions_open()],
                                     ["BTCUSDT-PERP.BINANCE"])
                    counts = finished.observer.lifecycle[iid]
                finally:
                    finished.engine.dispose()
                texts = {"start": window.start, "end": window.end}
                coverage = {"format": COVERAGE_FORMAT, "effective_config": texts, "export_receipts": done["receipts"],
                            "input_identity": {"market_day": day, "run_settlements": {"CCCUSDT": [at, price]}}}
                summary = {"input_start_utc": window.start, "period_end_utc": window.end, "market_day": day,
                           "per_coin": [{"instrument": iid, "counts": counts}, {"instrument": "BTCUSDT-PERP.BINANCE", "counts": {}}]}
                self.assertEqual([(item["type"], item["close_price"]) for item in lifecycle_events(coverage, summary)],
                                 [("InstrumentClose", price), ("InstrumentStatus", None)])
                coverage["input_identity"].pop("run_settlements")
                with self.assertRaisesRegex(engine_config.Refusal, "LIFECYCLE_BUNDLE_MISSING"):
                    lifecycle_events(coverage, summary)
        assert_refused(self, "EPISODE_SHAPE", export.export_catalogs, self.profile, day, ["CCCUSDT"], start, end,
                       settlements=settled)

    def test_a_comparisons_replay_gives_the_source_the_pre_close_its_run_did(self):
        """A contract still trading at the window's end, one its stored trades end and one its Paper run settled: the source
        hears it once, at that instant, membership ends there and only the export's identity may name it. Without it the
        run, which left at the notice, differed from its replay for no known cause."""
        from crosscheck import comparison
        from engine import report, run, strategy
        from engine.config import parse_window
        from engine.load import derived_instruments, entry_windows, lifecycle_events, load_strategy, read_market
        day, start, end = self.market_days[MAR], ns(date(2025, 2, 9)), ns(date(2025, 2, 12))
        source = tempdir(self.addCleanup, prefix="noticed-source-") / "strategy.py"
        source.write_text(HOLDER.replace("        self.subscribe_bars(self.bar_type)\n", LEAVER, 1))
        loaded = load_strategy(source, "Holder", hashlib.sha256(source.read_bytes()).hexdigest())
        window, at = parse_window(utc_text(start), utc_text(start), utc_text(end)), start + 100 * MINUTE * 10**6 + 17 * 10**9
        settled = {"CCCUSDT": (DELISTED * 10**6 - 60 * MINUTE * 10**6, "123")}
        for symbol, ended in (("BTCUSDT", None), ("CCCUSDT", None), ("CCCUSDT", settled)):
            iid, events = f"{symbol}-PERP.BINANCE", {}
            for notices in ({symbol: at}, None):
                with self.subTest(symbol=symbol, settled=bool(ended), notices=notices):
                    done = export.export_catalogs(self.profile, day, [symbol], start, end, fresh=True, split_halts=False,
                                                  settlements=ended, notices=notices)
                    self.addCleanup(shutil.rmtree, done["root"], True)
                    piece, = done["receipts"][symbol]["pieces"]
                    output = tempdir(self.addCleanup, prefix="noticed-replay-")
                    finished, _, _ = run.replay(read_market(Path(done["root"]), [symbol], day, start, end), window, loaded,
                                                {symbol: ((0, 10**20),)}, output)
                    try:
                        report.write_order_events(finished.cache.orders(), output / "events.gz")
                        counts = finished.observer.lifecycle.get(iid, {})
                    finally:
                        finished.engine.dispose()
                    events[bool(notices)] = [json.loads(line) for line in gzip.decompress(
                        (output / "events.gz").read_bytes()).splitlines()]
                    if not notices:
                        continue
                    self.assertEqual([event["ts_event"] for event in events[True] if event["type"] == "OrderInitialized"
                                      and "MARKET_EXIT" in str(event["tags"])], [at])
                    # As in the run: nothing ends it before the notice, which a source that reads its end would act on.
                    self.assertEqual(strategy.STRATEGIES[iid].seen, [((start, ns(MAR)),), ((start, at),)])
                    named = {"market_day": day, "run_notices": notices} | (
                        {"run_settlements": {name: list(value) for name, value in ended.items()}} if ended else {})
                    self.assertEqual([derived_instruments([piece], ended, given) for given in (
                        notices, None, {symbol: at + 1}, {"ETHUSDT": at})], [{iid}, *[set()] * 3])
                    coverage = {"format": COVERAGE_FORMAT, "export_receipts": done["receipts"], "input_identity": named,
                                "effective_config": {"start": window.start, "trade_start": window.start, "end": window.end},
                                "membership": {"market_day": day, "membership": {symbol: [[start, end]]}}}
                    summary = {"input_start_utc": window.start, "period_start_utc": window.start, "period_end_utc": window.end,
                               "market_day": day, "per_coin": [{"instrument": iid, "counts": counts}]}
                    lifecycle_events(coverage, summary)  # the native counts are the receipt's
                    self.assertEqual(entry_windows(coverage, summary), {iid: ((start, at),)})
            verdicts = [comparison.compare({"bars": [], "events": events[True]}, events[given], {symbol: []}, None, start,
                                           end)["groups"] for given in (True, False)]
            self.assertEqual([[(group["class"] == "same", group.get("cause")) for group in groups] for groups in verdicts],
                             [[(True, None)], [(False, "unexplained")]])
        for given in ({"split_halts": True, "fresh": True}, {"split_halts": False, "fresh": False}):
            assert_refused(self, "EPISODE_SHAPE", export.export_catalogs, self.profile, day, ["BTCUSDT"], start, end,
                           notices={"BTCUSDT": at}, **given)


LEAVER = '''        self.subscribe_bars(self.bar_type)
        self.subscribe_instrument_status(self.iid)

    def on_instrument_status(self, status):
        if status.action.name == "PRE_CLOSE":
            self.seen.append(tuple(self.membership))
            self.cancel_all_orders(self.iid)
            for position in self.cache.positions_open(instrument_id=self.iid):
                self.close_position(position, tags=["MARKET_EXIT"])
'''
HOLDER = '''
from decimal import Decimal
from nautilus_trader.model import OrderSide, Price, Quantity
from nautilus_trader.trading import Strategy


class Holder(Strategy):
    """Buys on its first bar, with a stop far below, and holds."""

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.bar_type, self.sent = instrument_id, bar_type, False
        self.membership, self.seen = kw["universe_membership"], []

    def on_start(self):
        self.subscribe_bars(self.bar_type)

    def _priced(self, value):
        made = self.cache.instrument(self.iid)
        tick = made.price_increment.as_decimal()
        return Price.from_str(f"{value // tick * tick:.{made.price_precision}f}")

    def _size(self):
        return Quantity.from_str(f"{Decimal('0.1'):.{self.cache.instrument(self.iid).size_precision}f}")

    def on_bar(self, bar):
        if not self.sent:
            self.sent = True
            self.seen.append(tuple(self.membership))
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, self._size(),
                                                       self._priced(bar.close.as_decimal() * Decimal("1.01"))))

    def on_position_opened(self, event):
        self.submit_order(self.order_factory.stop_market(self.iid, OrderSide.SELL, self._size(), self._priced(Decimal(1)),
                                                         reduce_only=True), position_id=event.position_id)

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


class HaltTests(unittest.TestCase):
    """CCCUSDT stops on 2025-02-10, shows zero-volume minutes for a week and trades again from 2025-03-05."""

    RESUMED = day_ms(date(2025, 3, 5))

    @classmethod
    def setUpClass(cls):
        cls.profile, cache = directory(cls.addClassCleanup), tempdir(cls.addClassCleanup, prefix="market-cache-")
        found = exchange()
        filler = [(*row[:5], "0", *row[6:]) for row in minutes(DELISTED, DELISTED + 7 * DAY)]
        found.klines("monthly", "LAST", "CCCUSDT", "2025-02", minutes(day_ms(FEB), DELISTED) + filler)
        found.klines("monthly", "LAST", "CCCUSDT", "2025-03", minutes(cls.RESUMED, day_ms(APR), base=7.0))
        found.klines("monthly", "MARK", "CCCUSDT", "2025-03", minutes(cls.RESUMED, day_ms(APR), mark=True, base=7.0))
        found.funding_month("CCCUSDT", "2025-03", [(at + 3, "0.0001") for at in range(cls.RESUMED, day_ms(APR),
                                                                                     EIGHT_HOURS)])
        with serving(found):
            for month in (JAN, FEB, MAR):
                done = store.import_month(cls.profile, month, cache, 1, ["BTCUSDT", "CCCUSDT"], log=lambda line: None)
                klines.import_month(cls.profile, month, cache, ["1d"], log=lambda line: None)
        cls.day = done["market_day"]
        # the first traded minute: every 7th LAST minute does not trade, the stop's last minute included
        traded = [row[0] for row in minutes(day_ms(JAN), DELISTED) if row[5] != "0"]
        cls.stop = traded[-1] + MINUTE
        cls.start = next(row[0] for row in minutes(cls.RESUMED, cls.RESUMED + DAY) if row[5] != "0")

    def exported(self, start: date, end: date) -> tuple[dict, list[dict]]:
        done = export.export_catalogs(self.profile, self.day, ["CCCUSDT", "BTCUSDT"], ns(start), ns(end), fresh=True)
        self.addCleanup(shutil.rmtree, done["root"], True)
        self.assertIsNone(done["receipts"]["BTCUSDT"]["pieces"][0]["episode"])
        return done, done["receipts"]["CCCUSDT"]["pieces"]

    @staticmethod
    def days(done: dict, piece: dict) -> int:
        """The daily klines exported into one piece's Catalog."""
        from nautilus_trader.persistence import ParquetDataCatalog
        catalog = ParquetDataCatalog(str(Path(done["root"]) / "CCCUSDT" / piece["catalog_dir"]))
        return len(catalog.query_bars([f"{piece['instrument_id']}-1-DAY-LAST-EXTERNAL"]))

    def test_a_halt_inside_the_window_splits_the_contract(self):
        from engine.load import derived_instruments, read_market
        done, pieces = self.exported(FEB, date(2025, 3, 20))
        first, second = "CCCUSDT-E1-PERP.BINANCE", "CCCUSDT-E2-PERP.BINANCE"
        self.assertEqual([piece["episode"] for piece in pieces],
                         [lifecycle.derived_episode("CCCUSDT", first, self.stop * 1_000_000),
                          lifecycle.derived_episode("CCCUSDT", second, None, self.start * 1_000_000)])
        self.assertEqual(pieces[0]["last_bar_ns"], self.stop * 1_000_000 - 1_000_000)  # no zero-volume tail
        self.assertEqual(pieces[1]["first_bar_ns"], (self.start + MINUTE - 1) * 1_000_000)
        self.assertEqual([piece["counts"]["instrument_status"] for piece in pieces], [1, 0])
        self.assertEqual(derived_instruments(pieces), {first, second})
        rows = read_market(Path(done["root"]), ["CCCUSDT"], self.day, ns(FEB), ns(date(2025, 3, 20)))
        self.assertEqual([str(row["instrument_id"]) for row in rows], [first, second])
        # the second's daily klines are its own days only: 5..19 March
        from nautilus_trader.persistence import ParquetDataCatalog
        days = ParquetDataCatalog(str(rows[1]["catalog_path"])).query_bars([f"{second}-1-DAY-LAST-EXTERNAL"])
        self.assertEqual(len(days), 15)
        for broken in (pieces[::-1], pieces[1:], [pieces[0], {**pieces[1], "episode": {
                **pieces[1]["episode"], "start_ns": self.stop * 1_000_000}}], [{**pieces[0], "episode": {
                **pieces[0]["episode"], "events": []}}, pieces[1]]):
            self.assertEqual(derived_instruments(broken), set())

    def test_a_span_its_bundle_leaves_out_is_derived_beside_the_listed_one(self):
        """#4550: a bundle listing a contract's noticed delisting but not its relaunch (no launch notice) exported only
        the listed episode, dropping every trade after the relaunch; the span it leaves out is derived from the stored
        trades under its number."""
        from engine.load import read_market
        first, second = "CCCUSDT-E1-PERP.BINANCE", "CCCUSDT-E2-PERP.BINANCE"

        def status(action, at):
            return {"type": "InstrumentStatus", "instrument_id": first, "action": action, "ts_event": at,
                    "ts_init": at, "reason": "delisting", "trading_event": None, "is_trading": None,
                    "is_quoting": None, "is_short_sell_restricted": None}
        closed = (self.stop - MINUTE) * 1_000_000
        body = {"format": lifecycle.FORMAT, "market_day": self.day, "episodes": [
            {"symbol": "CCCUSDT", "instrument_id": first, "start_ns": 0, "sources": ["notice.txt"],
             "events": [status("PRE_CLOSE", closed - 3 * DAY * 1_000_000), status("CLOSE", closed)]}]}
        files = {"lifecycle.json": json.dumps(body).encode(), "notice.txt": b"the exchange notice"}
        episodes = lifecycle.validate_lifecycle(body, self.day, files)
        start, end = ns(FEB), ns(date(2025, 3, 20))
        done = export.export_catalogs(self.profile, self.day, ["CCCUSDT"], start, end, episodes, files, fresh=True)
        self.addCleanup(shutil.rmtree, done["root"], True)
        pieces = done["receipts"]["CCCUSDT"]["pieces"]
        self.assertEqual([piece["episode"] for piece in pieces],
                         [episodes["CCCUSDT"][0], lifecycle.derived_episode("CCCUSDT", second, None, self.start * 1_000_000)])
        self.assertEqual(pieces[1]["first_bar_ns"], (self.start + MINUTE - 1) * 1_000_000)
        rows = read_market(Path(done["root"]), ["CCCUSDT"], self.day, start, end)
        self.assertEqual([str(row["instrument_id"]) for row in rows], [first, second])
        listed_twice = {"CCCUSDT": [*episodes["CCCUSDT"], {**episodes["CCCUSDT"][0], "instrument_id": "CCCUSDT-E3-PERP.BINANCE"}]}
        assert_refused(self, "EPISODE_SHAPE", lifecycle.listed_spans, "CCCUSDT", listed_twice["CCCUSDT"],
                       [(self.stop, self.start)])

    def test_a_window_that_meets_one_span_keeps_the_contracts_name(self):
        from engine.load import derived_instruments
        name = "CCCUSDT-PERP.BINANCE"
        for label, start, end, episode in (
                ("before the halt", JAN, date(2025, 2, 5), None),
                ("ends in the halt", JAN, date(2025, 3, 1),
                 lifecycle.derived_episode("CCCUSDT", name, self.stop * 1_000_000)),
                ("in the halt", date(2025, 2, 12), date(2025, 2, 25),
                 lifecycle.derived_episode("CCCUSDT", name, self.stop * 1_000_000)),
                ("starts in the halt", date(2025, 2, 12), date(2025, 3, 20),
                 lifecycle.derived_episode("CCCUSDT", name, None, self.start * 1_000_000)),
                ("after it, the same month", date(2025, 3, 10), date(2025, 3, 20),
                 lifecycle.derived_episode("CCCUSDT", name, None, self.start * 1_000_000))):
            with self.subTest(label):
                done, (piece,) = self.exported(start, end)
                self.assertEqual((piece["index"], piece["instrument_id"], piece["episode"]), (None, name, episode))
                self.assertEqual(derived_instruments([piece]), {name} if episode else set())
                if episode and episode["start_ns"]:
                    self.assertGreaterEqual(piece["first_bar_ns"], episode["start_ns"])
                    self.assertEqual(self.days(done, piece), 15)

    def test_the_replay_a_run_is_compared_with_keeps_the_contract_whole(self):
        done = export.export_catalogs(self.profile, self.day, ["CCCUSDT"], ns(FEB), ns(date(2025, 3, 20)), fresh=True,
                                      split_halts=False)
        self.addCleanup(shutil.rmtree, done["root"], True)
        piece, = done["receipts"]["CCCUSDT"]["pieces"]
        self.assertEqual((piece["instrument_id"], piece["episode"]), ("CCCUSDT-PERP.BINANCE", None))
        self.assertGreater(HaltTests.days(done, piece), 15 + 40)

    def test_a_resumption_at_a_month_start_waits_whatever_the_window_start(self):
        feb, halt = day_ms(FEB), [(day_ms(FEB) + 5 * DAY, day_ms(MAR))]
        for start in (feb, day_ms(MAR), day_ms(MAR) + 5 * DAY):
            episodes, _ = lifecycle.trading_spans("CCCUSDT", halt, None, start * 1_000_000, ns(APR))
            self.assertEqual(episodes[-1]["start_ns"], ns(MAR))

    def test_membership_waits_for_the_month_after_a_resumption(self):
        from engine.load import episode_membership
        resumed = lifecycle.derived_episode("CCCUSDT", "CCCUSDT-PERP.BINANCE", None, self.start * 1_000_000)
        self.assertEqual(episode_membership(((ns(MAR), ns(APR)),), resumed), ())
        self.assertEqual(episode_membership(((ns(MAR), ns(date(2025, 6, 1))),), resumed), ((ns(APR), ns(date(2025, 6, 1))),))
        stated = {**resumed, "sources": ["notice.txt"]}
        self.assertEqual(episode_membership(((ns(MAR), ns(APR)),), stated), ((self.start * 1_000_000, ns(APR)),))


def stamps(market: dict) -> dict:
    """Every file of a market directory with its identity."""
    return {path: (path.stat().st_ino, path.stat().st_mtime_ns) for path in Path(market["root"]).rglob("*.parquet")}


class ImportRefusalTests(unittest.TestCase):
    """What an import refuses on a market another hand changed; each refusal leaves the files as they were."""

    @classmethod
    def setUpClass(cls):
        cls.market = directory(cls.addClassCleanup)
        cls.cache = tempdir(cls.addClassCleanup, prefix="market-cache-")
        cls.exchange = exchange()
        with serving(cls.exchange):
            for month in (JAN, FEB):
                store.import_month(cls.market, month, cls.cache, 1, ["BTCUSDT", "CCCUSDT"], log=lambda line: None)

    def refused(self, code: str, market: dict | None = None) -> Refusal:
        market = market or self.market
        before = stamps(market)
        with serving(self.exchange):
            caught = refused(store.import_month, market, MAR, self.cache, 1, ["BTCUSDT", "CCCUSDT"],
                             log=lambda line: None)
        self.assertEqual(caught.code, code, caught.message)
        self.assertEqual(stamps(market), before)
        return caught

    def copy(self) -> dict:
        market = directory(self.addCleanup)
        shutil.copytree(self.market["root"], market["root"], dirs_exist_ok=True)
        return market

    def test_an_import_refuses_what_it_cannot_append_to(self):
        market = self.copy()
        planted = forged(market, "universe_month", date(2099, 1, 1), rows={
            "universe_rule": ["other-rule-v1"], "month": [date(2099, 1, 1)], "symbol": ["XUSDT"]})
        failed = self.refused("DATA_TESTS_FAILED", market)
        self.assertEqual(set(failed.missing), {"universe_members_traded_on_the_eve", "universe_members_have_terms",
                                               "universe_rule_is_recorded"})  # XUSDT: no bars, terms or rule
        self.assertEqual(list(Path(market["root"]).rglob(".*.tmp")), [])
        planted.unlink()
        holder = files.open_market(market, "import")
        with files.lock(holder):  # an import running elsewhere
            self.refused("CONCURRENT_IMPORT", market)
        with serving(self.exchange):
            done = store.import_month(market, MAR, self.cache, 1, ["BTCUSDT", "CCCUSDT"], log=lambda line: None)
        self.assertEqual(done["universe_members"], ["BTCUSDT"])


def on(day: date):
    """The import's clock on `day` at noon UTC: the current month runs through the day before."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(day.year, day.month, day.day, 12, tzinfo=tz)
    return patch.object(importers, "datetime", Clock)


class LaterImportTests(unittest.TestCase):
    """Imports after the first months: a later terms change, a current month completed and several workers."""

    def database(self, scope=("BTCUSDT",), months=(JAN, FEB), workers: int = 1) -> tuple[dict, Exchange, list]:
        profile = directory(self.addCleanup)
        self.cache = Path(tempfile.mkdtemp(prefix="market-cache-"))  # its own: what is published differs per test
        self.addCleanup(shutil.rmtree, self.cache, True)
        found = exchange()
        with serving(found):
            results = [store.import_month(profile, month, self.cache, workers, list(scope), log=lambda line: None)
                       for month in months]
        return profile, found, results

    def test_a_rebuilt_directory_trades_old_market_days_on_its_earliest_terms(self):
        profile, _, _ = self.database()
        market = files.open_market(profile, "reader")
        rows = [row for batch in files.read_table(market, None, "instrument", ["BTCUSDT"]) for row in batch.to_pylist()]
        market_day = date(2025, 2, 10).isoformat()
        rebuilt = day_ms(date(2026, 11, 4))
        first, later = {**rows[0], "observed_at": rebuilt}, {**rows[0], "observed_at": rebuilt + 1, "price_increment": "0.5"}
        self.write_terms(market, [first, later])
        self.assertEqual(instrument.terms(market, market_day, "BTCUSDT")["observed_at"], rebuilt)
        before_listing = date(2024, 12, 31).isoformat()
        assert_refused(self, "UNKNOWN_SYMBOL", instrument.terms, market, before_listing, "BTCUSDT")

    def test_an_export_takes_the_terms_of_its_terms_day(self):
        """A Live run's comparison replays on the run's terms (live.compare): those of an earlier market day."""
        profile, _, _ = self.database()
        market = files.open_market(profile, "reader")
        rows = [row for batch in files.read_table(market, None, "instrument", ["BTCUSDT"]) for row in batch.to_pylist()]
        changed = day_ms(date(2025, 2, 20))
        self.write_terms(market, [*rows, {**rows[-1], "observed_at": changed, "max_quantity": "7"}])
        early, late = date(2025, 2, 10).isoformat(), date(2025, 2, 27).isoformat()
        start, end = ns(date(2025, 2, 1)), ns(date(2025, 2, 2))
        root = tempdir(self.addCleanup, prefix="market-export-test-")

        def made(**given) -> str:
            done = export.export_catalogs(profile, late, ["BTCUSDT"], start, end, root=root, **given)
            from nautilus_trader.persistence import ParquetDataCatalog
            return str(ParquetDataCatalog(done["root"] + "/BTCUSDT").instruments()[0].max_quantity)
        self.assertEqual(made(), "7")
        self.assertNotEqual(made(terms_day=early), "7")
        assert_refused(self, "MARKET_DAY_UNRESOLVED", export.export_catalogs, profile, early, ["BTCUSDT"], start, end,
                       terms_day=late)

    def test_a_contract_that_listed_after_the_window_is_no_hole(self):
        """#6517: its export says when it listed, so the audit asks no bar of it. BBBUSDT's first minute is LISTED."""
        from engine.load import derived_instruments, read_market
        profile, _, _ = self.database(("BBBUSDT", "BTCUSDT"))
        market = files.open_market(profile, "reader")
        rows = [row for batch in files.read_table(market, None, "instrument") for row in batch.to_pylist()]
        day, iid, start = date(2025, 2, 27).isoformat(), "BBBUSDT-PERP.BINANCE", ns(JAN)
        root = tempdir(self.addCleanup, prefix="market-export-test-")

        def episode(end_ms: int, *listings, kind: str = "COIN"):
            """The episode of BBBUSDT's export to `end_ms`, given one terms row for each of `listings`."""
            row = next(row for row in rows if row["symbol"] == "BBBUSDT")
            stated = [json.loads(row["classification"]) | {"underlying_type": "COIN" if number else kind}
                      | ({} if at is None else {"onboard_date": at}) for number, at in enumerate(listings)]
            self.write_terms(market, [{**row, "observed_at": row["observed_at"] + number, "classification": json.dumps(one)}
                                      for number, one in enumerate(stated)]
                             + [row for row in rows if row["symbol"] == "BTCUSDT"])
            done = export.export_catalogs(profile, day, ["BBBUSDT", "BTCUSDT"], start, end_ms * 1_000_000, root=root)
            self.assertIsNone(done["receipts"]["BTCUSDT"]["pieces"][0]["episode"])
            piece, = done["receipts"]["BBBUSDT"]["pieces"]
            if piece["episode"] is not None:
                self.assertEqual(derived_instruments([piece]), {iid})
                self.assertEqual((piece["last_bar_ns"], set(piece["counts"].values())), (None, {0}))
                self.assertEqual(len(read_market(Path(done["root"]), ["BBBUSDT", "BTCUSDT"], day, start, end_ms * 1_000_000)), 2)
            return piece["episode"]
        listed = lifecycle.derived_episode("BBBUSDT", iid, None, LISTED * 1_000_000)
        before = LISTED - 5 * DAY
        self.assertIsNone(episode(before, None))  # not known
        self.assertEqual(episode(before, None, LISTED), listed)  # kept exports are made again once it is
        self.assertEqual(episode(LISTED, LISTED), listed)  # at the window's end
        self.assertEqual(episode(before, LISTED, LISTED + 90 * DAY), listed)  # Binance restated it: the first counts
        self.assertEqual(episode(before, LISTED, LISTED + 90 * DAY, kind="PREMARKET"), listed)
        self.assertIsNone(episode(before, before - MINUTE))  # it had listed: its bars are missing
        self.assertIsNone(episode(LISTED + DAY, LISTED + 2 * DAY))  # the window holds bars of it
        self.assertIsNone(episode(before, LISTED + DAY + MINUTE))  # listed again: it traded before that listing

    def test_only_a_trade_minute_shows_that_a_contract_had_listed(self):
        """Binance publishes a contract's mark price before it lists, and the import keeps it."""
        start, end = day_ms(JAN), day_ms(date(2025, 1, 3))
        profile, times = directory(self.addCleanup), start + np.arange(3 * 1440, dtype=np.int64) * MINUTE
        bars = {**bars_of(times), ("NEWUSDT", "MARK"): bars_of(times)["BTCUSDT", "MARK"]}
        terms = {"price_increment": "0.01", "size_increment": "0.001"}
        day = seed(profile, month="2025-01", through="2025-01-04", terms=[("BTCUSDT", terms), ("NEWUSDT", terms)], bars=bars,
                   funding={symbol: [(start + EIGHT_HOURS * i, Decimal("0.0001")) for i in range(9)]
                            for symbol in ("BTCUSDT", "NEWUSDT")}, members=[(JAN, "BTCUSDT")])
        market = files.open_market(profile, "reader")
        rows = [row for batch in files.read_table(market, None, "instrument") for row in batch.to_pylist()]
        self.write_terms(market, [{**row, "classification": json.dumps(json.loads(row["classification"]) | {"onboard_date": end})}
                                  for row in rows])
        done = export.export_catalogs(profile, day, ["BTCUSDT", "NEWUSDT"], ns(JAN), end * 1_000_000, fresh=True)
        self.addCleanup(shutil.rmtree, done["root"], True)
        piece, = done["receipts"]["NEWUSDT"]["pieces"]
        self.assertEqual((piece["episode"]["start_ns"], set(piece["counts"].values())), (end * 1_000_000, {0}))

    def test_an_import_records_each_listing_once(self):
        """A row stored before the listing time was gets one successor; exchangeInfo leaving it out later adds none."""
        profile, found, _ = self.database(months=(JAN,))

        def appended(month: date, onboard: int | None) -> int:
            item = next(item for item in found.info if item["symbol"] == "BTCUSDT")
            item.pop("onboardDate", None)
            item.update({} if onboard is None else {"onboardDate": onboard})
            found.server_time += DAY
            with serving(found):
                done = store.import_month(profile, month, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
            return done["instruments_appended"]
        self.assertEqual([appended(FEB, day_ms(JAN)), appended(MAR, None)], [1, 0])
        market = files.open_market(profile, "reader")
        self.assertEqual(instrument.listings(market, ["BTCUSDT"]), {"BTCUSDT": day_ms(JAN)})

    def test_a_file_lacking_a_column_of_its_table_refuses(self):
        """0.x keeps no compatibility: a file an earlier version wrote without a column is not read as null."""
        profile, _, _ = self.database(months=(JAN,))
        market = files.open_market(profile, "reader")
        held = pq.read_table(market.root / "instrument.parquet")
        pq.write_table(held.drop_columns(["max_market_quantity"]), market.root / "instrument.parquet")
        assert_refused(self, "CHECK_FAILED", rows, profile, "instrument", ["BTCUSDT"])

    def write_terms(self, market, rows) -> None:
        table = pa.Table.from_pylist(rows, schema=schema.TABLES["instrument"].schema)
        pq.write_table(table, market.root / "instrument.parquet")

    def test_the_input_fingerprint_does_not_follow_the_market_day_or_the_observation(self):
        profile, _, _ = self.database()
        market = files.open_market(profile, "reader")
        market_day = date(2025, 2, 27).isoformat()
        first = self.fingerprint(profile, market_day)
        rows = [row for batch in files.read_table(market, None, "instrument", ["BTCUSDT"]) for row in batch.to_pylist()]
        self.write_terms(market, [{**row, "observed_at": row["observed_at"] + 86_400_000} for row in rows])
        self.assertEqual(self.fingerprint(profile, market_day), first, "only observed later")
        self.write_terms(market, [{**row, "max_quantity": "7"} for row in rows])
        self.assertNotEqual(self.fingerprint(profile, market_day), first, "other terms")

    def test_a_later_terms_row_never_reclassifies_a_contract(self):
        profile, found, _ = self.database(scope=("BBBUSDT", "BTCUSDT", "CCCUSDT"))
        for item in found.info:
            if item["symbol"] == "BTCUSDT":  # a delisting contract reported SETTLING without a contract type
                item["contractType"], item["status"] = "", "SETTLING"
        with serving(found):
            done = store.import_month(profile, MAR, self.cache, 1, ["BBBUSDT", "BTCUSDT", "CCCUSDT"],
                                      log=lambda line: None)
        self.assertEqual(done["universe_members"], ["BBBUSDT", "BTCUSDT"])
        found = rows(profile, "instrument", ["BTCUSDT"])["classification"].to_pylist()
        self.assertEqual([json.loads(item)["contract_type"] for item in found], ["PERPETUAL", ""])  # recorded

    def reused(self, profile, found: Exchange, *, listed: date, **contract) -> dict:
        """CCCUSDT, which stopped in February, is listed again as another contract and trades in March."""
        low = day_ms(listed)
        found.info = [item for item in found.info if item["symbol"] != "CCCUSDT"]
        found.contract("CCCUSDT", onboard=low, **contract)
        found.klines("monthly", "LAST", "CCCUSDT", "2025-03", minutes(low, day_ms(APR)))
        found.klines("monthly", "MARK", "CCCUSDT", "2025-03", minutes(low, day_ms(APR), mark=True))
        found.funding_month("CCCUSDT", "2025-03", [(at + 3, "0.0001") for at in range(low, day_ms(APR), EIGHT_HOURS)])
        with serving(found):
            return store.import_month(profile, MAR, self.cache, 1, ["BBBUSDT", "BTCUSDT", "CCCUSDT"],
                                      log=lambda line: None)

    def test_a_symbol_given_to_an_equity_stops_being_imported(self):
        equity = {"contract_type": "TRADIFI_PERPETUAL", "underlying": "EQUITY"}
        for status in ("TRADING", "BREAK"):
            with self.subTest(status=status):
                profile, found, _ = self.database(scope=("BBBUSDT", "BTCUSDT", "CCCUSDT"))
                done = self.reused(profile, found, listed=date(2025, 3, 5), status=status, **equity)
                self.assertEqual(done["excluded"], {"CCCUSDT": "contract_type:TRADIFI_PERPETUAL"})
                self.assertNotIn("CCCUSDT", done["per_symbol"])
                self.assertEqual(done["universe_members"], ["BBBUSDT", "BTCUSDT"])

    def test_the_months_of_a_coin_before_an_equity_took_its_symbol_are_imported_on_its_own_terms(self):
        scope = ["BBBUSDT", "BTCUSDT", "CCCUSDT", "DDDUSDT"]
        profile = directory(self.addCleanup)
        self.cache = Path(tempfile.mkdtemp(prefix="market-cache-"))
        self.addCleanup(shutil.rmtree, self.cache, True)
        found, low = exchange(), day_ms(date(2025, 3, 5))
        found.server_time = day_ms(APR)  # a directory built after the equity listed
        found.contract("CCCUSDT", onboard=low, tick="0.5", step="10", contract_type="TRADIFI_PERPETUAL", underlying="EQUITY")
        for kind in ("LAST", "MARK"):
            found.klines("monthly", kind, "CCCUSDT", "2025-03", minutes(low, day_ms(APR), mark=kind == "MARK"))
        # An equity never a coin before, with marks and funding published before it lists, as Binance does.
        found.contract("DDDUSDT", onboard=low, contract_type="TRADIFI_PERPETUAL", underlying="EQUITY")
        found.klines("monthly", "MARK", "DDDUSDT", "2025-02", minutes(low - 8 * DAY, day_ms(MAR), mark=True))
        found.funding_month("DDDUSDT", "2025-02", [(low - 8 * DAY, "0.0001")])
        with serving(found):
            first, second, third = (store.import_month(profile, month, self.cache, 1, scope, log=lambda line: None)
                                    for month in (JAN, FEB, MAR))
        self.assertEqual([item["excluded"] for item in (first, second, third)],
                         [{}, {}, dict.fromkeys(("CCCUSDT", "DDDUSDT"), "contract_type:TRADIFI_PERPETUAL")])
        self.assertEqual((second["per_symbol"]["DDDUSDT"]["rows"], second["per_symbol"]["DDDUSDT"]["funding"]), (0, 0))
        self.assertEqual((first["per_symbol"]["CCCUSDT"]["rows"], second["per_symbol"]["CCCUSDT"]["rows"]),
                         (2 * 31 * 1440, 2 * 9 * 1440))
        self.assertEqual(second["gaps"], {})
        self.assertEqual(second["universe_members"], ["BTCUSDT", "CCCUSDT"])
        self.assertEqual(third["universe_members"], ["BBBUSDT", "BTCUSDT"])
        self.assertEqual(rows(profile, "instrument", ["CCCUSDT"])["terms_source"].to_pylist(), ["exchange_info"])
        market = files.open_market(profile, "reader")
        for market_day in ("2025-02-28", "2025-03-31"):  # before and after the equity's terms were observed
            terms = instrument.terms(market, market_day, "CCCUSDT")
            self.assertEqual((terms["terms_source"], terms["price_increment"]), ("inferred", "0.01"))

    def test_a_month_whose_symbol_an_equity_took_has_no_member_of_it(self):
        """#3977: the coin traded to the month's eve, but the import classifies the month as the equity's."""
        profile, found, _ = self.database(scope=("BBBUSDT", "BTCUSDT", "CCCUSDT"), months=())
        for kind in ("LAST", "MARK"):
            found.klines("monthly", kind, "CCCUSDT", "2025-02", minutes(day_ms(FEB), day_ms(MAR), mark=kind == "MARK"))
        found.funding_month("CCCUSDT", "2025-02", [(at + 3, "0.0001") for at in range(day_ms(FEB), day_ms(MAR), EIGHT_HOURS)])
        with serving(found):
            for month in (JAN, FEB):
                store.import_month(profile, month, self.cache, 1, ["BBBUSDT", "BTCUSDT", "CCCUSDT"], log=lambda line: None)
        done = self.reused(profile, found, listed=date(2025, 3, 5), contract_type="TRADIFI_PERPETUAL", underlying="EQUITY")
        self.assertEqual(done["excluded"], {"CCCUSDT": "contract_type:TRADIFI_PERPETUAL"})
        self.assertEqual(done["universe_members"], ["BBBUSDT", "BTCUSDT"])

    def test_a_coin_listed_again_is_still_imported(self):
        profile, found, _ = self.database(scope=("BBBUSDT", "BTCUSDT", "CCCUSDT"))
        done = self.reused(profile, found, listed=date(2025, 3, 5))
        self.assertEqual((done["excluded"], done["per_symbol"]["CCCUSDT"]["bars"]["LAST"]), ({}, 27 * 1440))

    def test_a_stored_inferred_row_refuses_instead_of_classifying(self):
        """An earlier version stored inferred terms; the 0.7.0 cutover removes them (#5095)."""
        assert_refused(self, "CHECK_FAILED", universe.contract_in_month, "XUSDT",
                       [{"observed_at": 0, "classification": None}], None, FEB)

    def test_which_contract_bears_a_symbol_in_a_month(self):
        def row(at: date, kind: str, underlying: str) -> dict:
            return {"observed_at": day_ms(at), "classification": json.dumps({
                "contract_type": kind, "quote_asset": "USDT", "underlying_type": underlying})}

        def item(kind: str, underlying: str, onboard: date) -> dict:
            return {"symbol": "XUSDT", "contract_type": kind, "underlying_type": underlying, "base_asset": "X",
                    "onboard_date": day_ms(onboard)}
        coin, equity = ("PERPETUAL", "COIN"), ("TRADIFI_PERPETUAL", "EQUITY")
        seen_coin, seen_equity = row(FEB, *coin), row(FEB, *equity)
        old, new = date(2025, 1, 5), date(2025, 3, 5)
        for label, seen, now, expected in (  # eligible in February, March, April
                ("coin then equity", [seen_coin], item(*equity, new), (True, False, False)),
                ("equity then coin", [seen_equity], item(*coin, new), (False, False, True)),
                ("same contract, other type", [seen_coin], item("PERPETUAL_DELIVERING", "COIN", old), (True, True, True)),
                ("premarket graduates", [row(FEB, "PERPETUAL", "PREMARKET")], item(*coin, old), (False, False, False)),
                ("settling", [seen_coin], item("", "COIN", new), (True, True, True)),
                ("gone", [seen_coin], None, (True, True, True)),
                ("equity gone again", [seen_coin, row(new, *equity)], None, (True, False, False)),
                ("equity settling", [seen_coin, row(new, *equity)], item("", "EQUITY", new), (True, False, False)),
                ("coin delivering, gone", [seen_coin, row(new, "PERPETUAL_DELIVERING", "COIN")], None, (True, True, True)),
                ("relisted coin delivering", [seen_coin], item("PERPETUAL_DELIVERING", "COIN", new), (True, True, True)),
                ("equity, then coin settling", [seen_equity, row(new, *coin)], item("", "COIN", new), (False, False, True)),
                ("equity between two coins, gone", [seen_coin, row(new, *equity), row(date(2025, 4, 5), *coin)], None,
                 (True, False, False)),
                ("equity, then a coin again", [seen_coin, row(new, *equity), row(date(2025, 3, 20), *coin)],
                 item(*coin, date(2025, 3, 20)), (True, False, True)),
                ("coin, equity never stored with a type", [seen_coin], item("", "EQUITY", new), (True, False, False)),
                ("equity settling, seen after the month", [seen_coin, row(date(2025, 4, 2), *equity)],
                 item("", "EQUITY", new), (True, False, False)),
                ("equity announced for April", [seen_coin, row(new, *equity)], item(*equity, APR), (True, True, False)),
                ("coin, then premarket graduates", [seen_coin, row(new, "PERPETUAL", "PREMARKET"), row(APR, *coin)],
                 item(*coin, new), (True, False, False)),
                ("first seen settling, relisted, settling", [row(FEB, "", "COIN"), row(new, *coin)],
                 item("", "COIN", new), (False, False, True)),
                ("premarket seen pending graduates", [row(FEB, "PERPETUAL", "PREMARKET")], item(*coin, new),
                 (False, False, False)),
                ("premarket graduates, gone", [row(FEB, "PERPETUAL", "PREMARKET"), row(new, *coin)], None,
                 (False, False, False)),
                ("never seen, after an earlier contract", [], item(*equity, new), (True, False, False)),
                ("never seen premarket", [], item("PERPETUAL", "PREMARKET", new), (False, False, False)),
                ("never seen, delivering", [], item("PERPETUAL_DELIVERING", "COIN", new), (False, False, False)),
                ("never seen, not yet listed", [], item(*equity, date(2025, 4, 11)), (True, True, False)),
                ("equity seen after it listed", [row(APR, *equity)], item(*equity, new), (True, False, False)),
                ("equity seen, gone", [row(APR, *equity)], None, (False, False, False)),
                # ANTUSDT, MDTUSDT, NUUSDT: a delisted coin's symbol an equity took, its terms alone stored
                ("coin's symbol an equity took", [row(date(2026, 1, 1), *equity)], item(*equity, new),
                 (True, False, False)),
                ("coin's symbol an equity took, equity gone", [row(date(2026, 1, 1), *equity)], None,
                 (False, False, False)),
                ("delisted coin, listed coin", [], item(*coin, new), (True, True, True))):
            with self.subTest(label):
                self.assertEqual(tuple(universe.contract_in_month("XUSDT", seen, now, at)["eligible"]
                                       for at in (FEB, MAR, APR)),
                                 expected)

    def tail(self, found: Exchange, *, close: str | None = None, rate: str = "0.0001", absent: int | None = None):
        """March from public REST only through 2025-03-10 (no March archive published yet)."""
        march = {key: value for key, value in found.archives.items() if "2025-03" in key}
        for key in march:
            del found.archives[key]
        low, high = day_ms(MAR), day_ms(date(2025, 3, 10))
        rows = minutes(low, high)
        if close is not None:  # REST reports another close for one minute than the archive will
            probe = low + 5 * DAY + 10 * MINUTE
            rows = [(r[0], r[1], max(r[2], close) if r[0] == probe else r[2], r[3], close if r[0] == probe else r[4],
                     *r[5:]) for r in rows]
        found.rest[("LAST", "BTCUSDT")] = [row for row in rows if row[0] != absent]  # a minute REST lacked
        found.rest[("MARK", "BTCUSDT")] = minutes(low, high, mark=True)
        found.funding["BTCUSDT"] = [(at + 5, rate) for at in range(low, high, EIGHT_HOURS)]  # REST's own jitter
        return march

    def test_completing_the_current_month_appends_only_its_tail(self):
        profile, found, _ = self.database()
        march = self.tail(found)
        with serving(found), on(date(2025, 3, 10)):
            first = store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual((first["through"], first["rows"], first["source_rows"]["rest"]),
                         ("2025-03-10", 2 * 9 * 1440, 2 * 9 * 1440))
        found.archives.update(march)
        with serving(found), on(date(2025, 4, 2)):
            done = store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual((done["through"], done["rows"], done["funding_rows"]), ("2025-04-01", 2 * 22 * 1440, 66))
        stored = rows(profile, "funding", ["BTCUSDT"], day_ms(MAR))["funding_time"].to_pylist()
        self.assertEqual((len(stored), stored[0]), (93, day_ms(MAR) + 5))  # one row per settlement; REST's time stays
        with serving(found):
            assert_refused(self, "MONTH_EXISTS", store.import_month, profile, MAR, self.cache, 1, ["BTCUSDT"],
                           log=lambda line: None)

    def test_a_crash_between_the_funding_and_the_bars_leaves_no_duplicates(self):
        profile, found, _ = self.database()
        bars = Path(profile["root"]) / "bar" / "2025-03.parquet"
        with serving(found), on(date(2025, 3, 10)):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        behind = bars.read_bytes()
        with serving(found), on(date(2025, 3, 20)):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        whole = rows(profile, "funding")
        bars.write_bytes(behind)  # the funding renamed into place, the bars not
        with serving(found), on(date(2025, 3, 20)):
            done = store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual(done["through"], "2025-03-20")
        self.assertTrue(rows(profile, "funding").equals(whole))
        bars.unlink()  # the same on the month's first import: the bars hold none of it
        with serving(found), on(date(2025, 3, 20)):
            done = store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual(done["through"], "2025-03-20")
        self.assertTrue(rows(profile, "funding").equals(whole))

    def test_an_import_places_the_funding_and_terms_before_the_members_and_the_bars_last(self):
        # A crash between two renames holds the market day back: members unlock a month's last day, whose market day
        # reads the terms observed the next day, and the bars move the newest day.
        profile, found, _ = self.database()
        for item in found.info:
            if item["symbol"] == "BTCUSDT":
                item["filters"][0]["tickSize"] = "0.10"
        placed, place = [], files.place

        def record(market, written):
            written = list(written)
            placed.append([item.relative.split("/")[0] for item in written])
            place(market, written)
        with serving(found), on(date(2025, 3, 10)), patch.object(files, "place", record):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual(placed, [["funding", "instrument.parquet", "universe_month", "bar"]])

    def follow_round(self, profile: dict, found: Exchange, day: date) -> dict:
        """A round of bars alone, at noon of `day`, once every archive it asks for is out."""
        scope = follow.Scope([], JAN, JAN, JAN, bar_symbols=["BTCUSDT"])
        with serving(found), on(day), patch.object(follow, "_bars_ready", return_value=True), \
                patch.object(follow, "_monthly"), patch.object(follow, "_holes"), \
                patch.object(store, "ProcessPoolExecutor", worker_pool):  # members outside the scope are read there
            return follow.run_round(profile, scope, self.cache, follow.Memory(),
                                    datetime(day.year, day.month, day.day, 12, tzinfo=UTC), lambda line: None)

    def fingerprint(self, profile: dict, market_day: str) -> str:
        """export_content_sha256 of a fresh export of February at `market_day`, with its membership file."""
        root = tempdir(self.addCleanup, prefix="market-export-")
        done = export.export_catalogs(profile, market_day, ["BTCUSDT"], ns(FEB), ns(MAR), fresh=True, root=root)
        market = files.open_market(profile, "reader")
        membership = root / "membership.json"
        membership.write_text(json.dumps(universe.membership_path(market, market_day, ns(MAR)), sort_keys=True))
        return inputs.export_fingerprint({"root": done["root"], "membership_file": membership, "symbols": ["BTCUSDT"]},
                                         True)["export_content_sha256"]

    def test_on_a_months_first_day_paper_covers_now_before_and_after_the_members_and_the_market_day_does_not_change(self):
        profile, found, _ = self.database()
        noon = ns(MAR) + 12 * 3_600_000_000_000
        eve = date(2025, 2, 28).isoformat()
        # Before the members (#6701): the newest day is the one before the eve, and the start computes them.
        self.enterContext(patch.dict(universe._BEGUN, clear=True))
        with serving(found):
            before_import = universe.selection(profile, None, None, noon)
        self.assertEqual((before_import[0], before_import[2]), (date(2025, 2, 27).isoformat(), ["BTCUSDT"]))
        assert_refused(self, "MARKET_DAY_UNRESOLVED", files.resolve_day, files.open_market(profile, "reader"), eve)
        self.follow_round(profile, found, MAR)
        self.assertEqual(rows(profile, "bar", ["BTCUSDT"], day_ms(MAR)).num_rows, 0)
        market_day, membership, chosen = universe.selection(profile, None, None, noon)
        self.assertEqual((market_day, chosen), (eve, ["BTCUSDT"]))
        self.assertEqual(membership["membership"]["BTCUSDT"], [[ns(FEB), ns(APR)]])
        self.assertEqual(membership, before_import[1])  # what the import recorded is what the start computed
        # The next round brings March's first day and new terms; the eve's export stays the same.
        before = self.fingerprint(profile, eve)
        self.assertNotEqual(self.fingerprint(profile, date(2025, 2, 27).isoformat()), before)  # it sees the rows
        found.server_time = day_ms(date(2025, 3, 2))
        found.contract("BTCUSDT", tick="0.1")
        self.follow_round(profile, found, date(2025, 3, 2))
        self.assertEqual(files.latest_day(files.open_market(profile, "reader")), MAR)
        self.assertGreater(rows(profile, "bar", ["BTCUSDT"], day_ms(MAR)).num_rows, 0)
        self.assertEqual(self.fingerprint(profile, eve), before)

    def test_a_start_computes_the_members_of_a_month_just_begun_and_no_others(self):
        """#6701: the bars end days before the month; Binance's daily klines give the days after them."""
        scope = ["BBBUSDT", "BTCUSDT", "CCCUSDT", "USDCUSDT"]
        self.enterContext(patch.dict(universe._BEGUN, clear=True))
        with on(date(2025, 2, 26)):
            profile, found, _ = self.database(scope=tuple(scope))
        market, day = files.open_market(profile, "reader"), date(2025, 2, 25)
        self.assertEqual(files.latest_day(market), day)
        whole = minutes(day_ms(FEB), day_ms(MAR))
        for symbol, last in (("BTCUSDT", MAR), ("BBBUSDT", date(2025, 2, 28))):  # BBBUSDT does not trade on the eve
            found.rest[("LAST", symbol)] = [row if row[0] < day_ms(last) else (*row[:5], "0.000", *row[6:]) for row in whole]

        def selected(at, now, until=None):
            with serving(found):
                return universe.selection(profile, at, None, now, until)
        minute = 60 * 10**9
        found.requests.clear()
        market_day, membership, chosen = selected(None, ns(MAR) + minute)
        self.assertEqual((market_day, chosen), (day.isoformat(), ["BTCUSDT"]))
        self.assertEqual(membership["membership"]["BTCUSDT"], [[ns(FEB), ns(APR)]])
        self.assertEqual(sum("/fapi/v1/klines" in url for url in found.requests), 2)  # CCCUSDT stopped before the bars' end
        self.assertEqual(selected(day.isoformat(), ns(MAR) + minute)[2], ["BTCUSDT"])  # the newest day by name
        self.assertEqual(sum("/fapi/v1/klines" in url for url in found.requests), 2)  # once a process
        for case, given in {"an older market day": (date(2025, 2, 20).isoformat(), ns(MAR) + minute),
                            "a month not begun": (None, ns(MAR) - minute, ns(MAR) + minute),
                            "a market further behind": (None, ns(date(2025, 3, 1 + universe.BEGUN_DAYS))),
                            "a later month": (None, ns(APR)),
                            "a window past it": (None, ns(MAR) + minute, ns(APR) + minute)}.items():
            with self.subTest(case):
                self.assertEqual(refused(selected, *given, error=Refusal).code, "UNIVERSE_NOT_COVERING_WINDOW")
        universe._BEGUN.clear()
        listed = next(item for item in found.info if item["symbol"] == "BTCUSDT")
        for case, change in {"listed since": lambda: listed.update(onboardDate=day_ms(date(2025, 2, 27))),
                             "listed no more": lambda: found.info.remove(listed)}.items():  # the klines would not be its own
            change()
            with self.subTest(case):
                refusal = refused(selected, None, ns(MAR) + minute, error=Refusal)
                self.assertEqual((refusal.code, "BTCUSDT" in str(refusal)), ("UNIVERSE_NOT_COVERING_WINDOW", True))
        found.info.append({**listed, "onboardDate": day_ms(JAN)})
        found.rest.clear()
        with patch.object(sources, "rest_klines", side_effect=refuse("SOURCE_UNREACHABLE", "no answer")):  # no guess without it
            self.assertEqual(refused(selected, None, ns(MAR) + minute, error=Refusal).code, "SOURCE_UNREACHABLE")

    def test_a_start_in_a_month_just_begun_goes_on_as_its_import_lands_and_asks_only_for_what_it_names(self):
        self.enterContext(patch.dict(universe._BEGUN, clear=True))
        with on(date(2025, 2, 26)):
            profile, found, _ = self.database(scope=("BBBUSDT", "BTCUSDT"))
        for symbol in ("BBBUSDT", "BTCUSDT"):
            found.rest[("LAST", symbol)] = minutes(day_ms(FEB), day_ms(MAR))

        def selected(symbols=None):
            with serving(found):
                return universe.selection(profile, None, symbols, ns(MAR) + 60 * 10**9)[2]
        found.requests.clear()
        self.assertEqual(selected(["BTCUSDT"]), ["BTCUSDT"])
        self.assertEqual(sum("/fapi/v1/klines" in url for url in found.requests), 1)
        market = files.open_market(profile, "import")
        with files.lock(market):  # the premium index follows the bars a day behind: it holds the market day back
            files.place(market, [files.write_file(market, "premium_index", FEB, "BTCUSDT",
                                                  [premiums("BTCUSDT", [day_ms(date(2025, 2, 25))])])])
        self.assertEqual(selected(), ["BBBUSDT", "BTCUSDT"])
        with serving(found), on(MAR):
            for month in (FEB, MAR):
                store.import_month(profile, month, self.cache, 1, ["BBBUSDT", "BTCUSDT"], log=lambda line: None)
        self.assertEqual(files.latest_market_day(files.open_market(profile, "reader")), "2025-02-25")
        found.requests.clear()
        self.assertEqual((selected(), found.requests), (["BBBUSDT", "BTCUSDT"], []))  # the recorded members

    def test_the_current_month_on_its_first_day_writes_its_members_only(self):
        scope = ["BBBUSDT", "BTCUSDT", "CCCUSDT"]
        profile, found, _ = self.database(scope=tuple(scope))
        with serving(found), on(MAR):
            first = store.import_month(profile, MAR, self.cache, 1, scope, log=lambda line: None)
            # With March's members the newest day is February's last, which reads them.
            self.assertEqual(first["market_day"], date(2025, 2, 28).isoformat())
            self.assertEqual(store.import_month(profile, MAR, self.cache, 1, scope, log=lambda line: None)
                             ["market_day"], first["market_day"])
            assert_refused(self, "MONTH_INVALID", store.import_month, profile, APR, self.cache, 1, scope,
                           log=lambda line: None)
        self.assertEqual((first["through"], first["rows"], first["funding_rows"], first["universe_members"]),
                         ("2025-03-01", 0, 0, ["BBBUSDT", "BTCUSDT"]))
        self.assertEqual(sorted(set(rows(profile, "universe_month")["month"].to_pylist())), [FEB, MAR])
        with serving(found), on(date(2025, 4, 2)):
            done = store.import_month(profile, MAR, self.cache, 1, scope, log=lambda line: None)
        self.assertEqual((done["through"], done["universe_members"]), ("2025-04-01", ["BBBUSDT", "BTCUSDT"]))
        self.assertEqual(done["rows"], 2 * 2 * 31 * 1440)

    def test_a_first_import_needs_a_closed_day(self):
        profile = directory(self.addCleanup)
        with serving(exchange()), on(MAR):
            assert_refused(self, "MONTH_INVALID", store.import_month, profile, MAR, Path(tempfile.mkdtemp()), 1,
                           ["BTCUSDT"], log=lambda line: None)

    def test_a_stored_minute_the_sources_now_contradict_refuses(self):
        profile, found, _ = self.database()
        march = self.tail(found, close="999.99")
        with serving(found), on(date(2025, 3, 10)):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        found.archives.update(march)
        with serving(found), on(date(2025, 4, 2)):
            refused = assert_refused(self, "MONTH_EXISTS", store.import_month, profile, MAR, self.cache, 1, ["BTCUSDT"],
                                     log=lambda line: None)
        self.assertIn(str(day_ms(MAR) + 5 * DAY + 10 * MINUTE), refused.missing)

    def test_a_minute_the_sources_add_inside_the_imported_part_refuses(self):
        profile, found, _ = self.database()
        absent = day_ms(MAR) + 5 * DAY + 10 * MINUTE
        march = self.tail(found, absent=absent)
        with serving(found), on(date(2025, 3, 10)):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        bars = rows(profile, "bar", ["BTCUSDT"], day_ms(MAR))
        self.assertNotIn(("LAST", absent), set(zip(bars["price_type"].to_pylist(), bars["ts_open"].to_pylist(),
                                                   strict=True)))
        found.archives.update(march)  # the archive holds the minute: it lies in the part the first import declared
        with serving(found), on(date(2025, 4, 2)):
            refused = assert_refused(self, "MONTH_EXISTS", store.import_month, profile, MAR, self.cache, 1, ["BTCUSDT"],
                                     log=lambda line: None)
        self.assertIn(str(absent), refused.missing)

    def test_a_stored_settlement_the_archive_now_contradicts_refuses(self):
        profile, found, _ = self.database()
        march = self.tail(found, rate="0.0002")
        with serving(found), on(date(2025, 3, 10)):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        found.archives.update(march)
        with serving(found), on(date(2025, 4, 2)):
            assert_refused(self, "MONTH_EXISTS", store.import_month, profile, MAR, self.cache, 1, ["BTCUSDT"],
                           log=lambda line: None)

    def daily(self, found: Exchange, first: date, through: date, wrong: int | None = None,
              price: str = "999.99") -> None:
        """BTCUSDT's daily archives of the days in [first, through), its LAST minute at `wrong` closing at another `price`."""
        for at in range(day_ms(first), day_ms(through), DAY):
            last = [(*row[:2], price, row[3], price, *row[5:]) if row[0] == wrong else row
                    for row in minutes(at, at + DAY)]
            found.klines("daily", "LAST", "BTCUSDT", clock.ms_day(at).isoformat(), last)
            found.klines("daily", "MARK", "BTCUSDT", clock.ms_day(at).isoformat(), minutes(at, at + DAY, mark=True))

    def march(self, profile: dict, found: Exchange, day: date) -> dict:
        with serving(found), on(day), patch.object(series, "datetime", importers.datetime):
            return store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)

    def test_a_day_is_not_stored_without_a_contract_whose_archive_may_still_come(self):
        """#6605: missing from exchangeInfo and REST's klines for one round, by hand before the archive is out (REST goes
        on answering funding, as for BTCSTUSDT on 2026-12-28); every later import of the month refused the day's minutes."""
        for held in (True, False):
            profile, found, _ = self.database(months=() if held else (JAN, FEB))
            self.tail(found)
            self.daily(found, MAR, date(2025, 3, 10))
            for kind in ("LAST", "MARK"):
                found.rest[(kind, "BBBUSDT")] = minutes(day_ms(MAR), day_ms(APR), mark=kind == "MARK")
            found.funding["BTCUSDT"] = found.funding["BBBUSDT"] = [
                (at + 5, "0.0001") for at in range(day_ms(MAR), day_ms(APR), EIGHT_HOURS)]

            def imported(day: int, profile=profile, found=found) -> int:
                with serving(found), on(date(2025, 3, day)), patch.object(series, "datetime", importers.datetime):
                    return store.import_month(profile, MAR, self.cache, 1, ["BBBUSDT", "BTCUSDT"],
                                              log=lambda line: None)["per_symbol"]["BTCUSDT"]["rows"]

            def published(symbol: str, day: int, found=found) -> None:
                at = day_ms(date(2025, 3, day))
                found.klines("daily", "LAST", symbol, clock.ms_day(at).isoformat(), minutes(at, at + DAY))

            if held:
                imported(10)
            delisted = self.copied(profile)
            with patch.object(found, "info", [item for item in found.info if item["symbol"] != "BTCUSDT"]):
                # The day closed yesterday; the one before too, no reference contract having it; LAST a day ahead of MARK.
                for day, out in ((11, ()), (12, ()), (12, ("BTCUSDT", "ETHUSDT"))):
                    for symbol in out:
                        published(symbol, 10)
                    with self.subTest(held=held, day=day, out=out):
                        self.assertEqual(refused(lambda day=day: imported(day)).code, "SOURCE_UNREACHABLE")
                published("ETHUSDT", 11)  # it never comes: the contract is gone, and holds the others no longer
                self.assertEqual(imported(13, delisted), 1440 if held else (10 + 9) * 1440)
            self.daily(found, date(2025, 3, 10), date(2025, 3, 20))
            self.assertEqual((imported(14), imported(15)), (2 * (4 if held else 13) * 1440, 2 * 1440))

    def test_coverage_names_the_ends_of_trading_without_funding(self):
        """#6605 D5: a first import that found no settlement at all told nothing of it."""
        profile, found, _ = self.database(months=())
        self.tail(found)
        whole, found.funding["BTCUSDT"] = found.funding["BTCUSDT"], []
        partly = directory(self.addCleanup)
        self.march(profile, found, date(2025, 3, 10))
        found.funding["BTCUSDT"] = whole[:-3]
        self.march(partly, found, date(2025, 3, 10))
        end = day_ms(date(2025, 3, 10))
        for market, told in ((profile, [[day_ms(MAR), end]]), (partly, [[whole[-4][0], end]])):
            fact, = coverage.diagnose_coverage(market, None, ["BTCUSDT"], "2025-03-01T00:00:00Z", "2025-03-10T00:00:00Z",
                                               None)["coverage"]
            self.assertEqual(fact["funding"]["uncovered_intervals_ms"], told)

    def copied(self, profile: dict) -> dict:
        market = directory(self.addCleanup)
        shutil.copytree(profile["root"], market["root"], dirs_exist_ok=True)
        return market

    def test_a_minute_only_the_daily_archive_held_wrong_stays_as_stored_when_the_month_is_completed(self):
        """#6605 D9: the monthly archive, out since, and REST agree against it."""
        profile, found, _ = self.database(months=())
        wrong = day_ms(MAR) + 5 * DAY + 10 * MINUTE
        march = self.tail(found)
        self.daily(found, MAR, APR, wrong)
        self.march(profile, found, date(2025, 3, 10))
        before = rows(profile, "bar", ["BTCUSDT"], day_ms(MAR))
        other = self.copied(profile)
        found.archives.update(march)
        self.assertEqual(self.march(profile, found, date(2025, 4, 2))["rows"], 2 * 22 * 1440)
        self.assertEqual(rows(profile, "bar", ["BTCUSDT"], day_ms(MAR), day_ms(date(2025, 3, 10))), before)
        # A stored minute that is no source's own row is refused as before.
        self.daily(found, date(2025, 3, 6), date(2025, 3, 7))
        shutil.rmtree(self.cache / sources.UM / "daily")
        with self.assertRaises(Refusal) as caught:
            self.march(other, found, date(2025, 4, 2))
        self.assertEqual((caught.exception.code, str(wrong) in caught.exception.missing), ("MONTH_EXISTS", True))

    def test_an_archive_republished_since_it_was_cached_is_fetched_again_once_its_cached_copy_is_refused(self):
        """#6605 D11: the cached ZIP agrees with its own .CHECKSUM, so every later import met the same refusal."""
        found, profile = exchange(), directory(self.addCleanup)
        self.cache = tempdir(self.addCleanup, prefix="market-cache-")
        day, wrong = date(2025, 1, 6), day_ms(date(2025, 1, 6)) + 10 * MINUTE
        self.daily(found, day, date(2025, 1, 7), wrong)  # against the monthly archive, and REST holds neither
        january = lambda: store.import_month(profile, JAN, self.cache, 1, ["BTCUSDT"], log=lambda line: None)  # noqa: E731
        with serving(found):
            self.assertEqual(refused(january).code, "SOURCE_CONFLICT")
            self.assertEqual(refused(january).code, "SOURCE_CONFLICT")
            self.daily(found, day, date(2025, 1, 7))
            self.assertEqual(january()["rows"], 2 * 31 * 1440)

    def test_the_archive_of_a_stored_day_stays_when_another_refusal_fetches_again(self):
        """It is what shows the stored wrong minute to be the archive's: without it every later import would refuse."""
        profile, found, _ = self.database(months=())
        wrong = day_ms(MAR) + 4 * DAY + 10 * MINUTE
        self.tail(found)
        self.daily(found, MAR, date(2025, 3, 20), wrong)
        self.march(profile, found, date(2025, 3, 10))
        self.daily(found, MAR, date(2025, 3, 20))
        found.klines("daily", "LAST", "BTCUSDT", "2025-03-07", minutes(day_ms(MAR), day_ms(MAR) + MINUTE), "1d")
        with serving(found), on(date(2025, 3, 10)), patch.object(series, "datetime", importers.datetime):
            self.assertIsNotNone(refused(lambda: klines.import_month(profile, MAR, self.cache, ["1d"], ["BTCUSDT"], lambda line: None)))
            self.assertEqual(refused(lambda: store.add_contracts(profile, MAR, self.cache, ["BTCUSDT"], 1, lambda line: None)).code,
                             "MONTH_EXISTS")
        # A later day's own archive is fetched again, and the refusal stands while Binance cannot be asked.
        self.daily(found, date(2025, 3, 11), date(2025, 3, 12), day_ms(date(2025, 3, 11)) + 10 * MINUTE, price="999.9912345678901")
        code = refused(lambda: self.march(profile, found, date(2025, 3, 12))).code
        self.assertEqual(code, "SCALE_LOSS")
        with patch.object(sources, "republished", side_effect=refuse("SOURCE_UNREACHABLE", "down")):
            self.assertEqual(refused(lambda: self.march(profile, found, date(2025, 3, 12))).code, code)
        self.daily(found, date(2025, 3, 11), date(2025, 3, 12))
        for day, held in ((12, 2), (13, 1)):
            self.assertEqual(self.march(profile, found, date(2025, 3, day))["rows"], 2 * held * 1440)

    def test_an_import_removes_what_a_killed_one_of_its_market_left(self):
        """#6605 D7: nothing else empties the volume of the import's working files."""
        temporary = tempdir(self.addCleanup, prefix="market-tmp-")
        profile, found = directory(self.addCleanup), exchange()
        self.cache = tempdir(self.addCleanup, prefix="market-cache-")
        script = ("import os, sys\nfrom market import files, importers\nmarket = files.open_market({'root': sys.argv[1]}, 'import')\n"
                  "with files.lock(market), importers.working(market) as work:\n    (work / 'x.arrow').write_bytes(b'x')\n    os._exit(9)\n")
        other = directory(self.addCleanup)
        for market in (profile, other):
            subprocess.run([sys.executable, "-c", script, market["root"]], cwd=Path(__file__).parents[2],
                           env={**os.environ, "TMPDIR": str(temporary)}, check=False)
        self.assertEqual(len(list(temporary.rglob("*.arrow"))), 2)
        with serving(found), patch.object(tempfile, "tempdir", str(temporary)):
            store.import_month(profile, JAN, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual(len(list(temporary.rglob("*.arrow"))), 1)  # another market's import may be running

    def test_the_current_month_imported_again_keeps_its_members(self):
        profile, found, _ = self.database()
        march = self.tail(found)
        with serving(found), on(date(2025, 3, 10)):
            store.import_month(profile, MAR, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
        members = rows(profile, "universe_month", None, day_ms(MAR), day_ms(APR))["symbol"].to_pylist() + ["XUSDT"]
        forged(profile, "universe_month", MAR, rows={
            "universe_rule": [universe.RULE] * len(members), "month": [MAR] * len(members), "symbol": members})
        found.archives.update(march)
        with serving(found), on(date(2025, 4, 2)):
            assert_refused(self, "UNIVERSE_CHANGED", store.import_month, profile, MAR, self.cache, 1, ["BTCUSDT"],
                           log=lambda line: None)

    def test_several_workers_give_the_one_worker_result(self):
        scope = ("BBBUSDT", "BTCDOMUSDT", "BTCUSDT", "CCCUSDT", "USDCUSDT")
        with patch.object(store, "ProcessPoolExecutor", worker_pool):  # spawned workers get the stand-in exchange
            _, _, many = self.database(scope=scope, months=(JAN, FEB, MAR), workers=3)
        _, _, one = self.database(scope=scope, months=(JAN, FEB, MAR), workers=1)
        drop = ("seconds",)
        self.assertEqual([{k: v for k, v in r.items() if k not in drop} for r in many],
                         [{k: v for k, v in r.items() if k not in drop} for r in one])

    def test_one_contract_prepared_here_keeps_this_process_pace(self):
        profile, cache = directory(self.addCleanup), Path(tempfile.mkdtemp(prefix="market-cache-"))
        self.addCleanup(shutil.rmtree, cache, True)
        with serving(exchange()), patch.object(sources, "REST_INTERVAL", 0.001), \
                patch.object(sources, "FUNDING_INTERVAL", 0.002), patch.object(store, "ProcessPoolExecutor", worker_pool):
            for month in (JAN, FEB):  # one job: prepared here (the other members are read in the pool)
                store.import_month(profile, month, cache, 4, ["BTCUSDT"], log=lambda line: None)
            self.assertEqual((sources.REST_INTERVAL, sources.FUNDING_INTERVAL), (0.001, 0.002))


class KlineTests(unittest.TestCase):
    """Binance's own klines of BTCUSDT's January, imported over its stored minutes: every interval in one file,
    each kline over whole minutes checked in price against them."""

    HOUR = 3_600_000

    def setUp(self):
        self.found = Exchange(server_time=day_ms(FEB))
        self.found.contract("BTCUSDT", onboard=day_ms(JAN))
        # Every minute traded: Binance's untraded minute repeats the close, which the stand-in's walking price does not.
        self.minutes = [(*row[:5], "1.5", *row[6:]) for row in minutes(day_ms(JAN), day_ms(FEB))]
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", self.minutes)
        self.found.klines("monthly", "MARK", "BTCUSDT", "2025-01", minutes(day_ms(JAN), day_ms(FEB), mark=True))
        self.found.funding_month("BTCUSDT", "2025-01", [(at + 3, "0.0001") for at in range(day_ms(JAN), day_ms(FEB), EIGHT_HOURS)])
        for interval, step in (("1d", DAY), ("1h", self.HOUR)):
            self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", native(self.minutes, step), interval)
        self.profile = directory(self.addCleanup)
        self.cache = tempdir(self.addCleanup, prefix="market-cache-")
        with serving(self.found):
            store.import_month(self.profile, JAN, self.cache, 1, ["BTCUSDT"], log=lambda line: None)

    def imported(self, intervals, month=JAN) -> dict:
        with serving(self.found):
            return klines.import_month(self.profile, month, self.cache, intervals, ["BTCUSDT"], log=lambda line: None)

    def test_a_month_holds_each_interval_once_and_a_second_import_adds_nothing(self):
        first = self.imported(["1d"])["per_symbol"]["BTCUSDT"]
        self.assertEqual(first["intervals"]["1d"] | {"source_rows": None},
                         {"rows": 31, "checked": 31, "unchecked": 0, "without_minutes": 0, "missing": 0, "unlike_minutes": 0,
                          "volume_replaced": 0, "volume_short": 0, "source_rows": None})
        second = self.imported(["1h", "1d"])["per_symbol"]["BTCUSDT"]
        self.assertEqual((second["rows"], second["intervals"]["1d"]["rows"]), (31 * 24, 0))
        stored = rows(self.profile, "kline", ["BTCUSDT"])
        self.assertEqual(sorted(set(zip(stored["interval"].to_pylist(), stored["symbol"].to_pylist(), strict=True))),
                         [("1d", "BTCUSDT"), ("1h", "BTCUSDT")])
        self.assertEqual(len(stored["ts_open"]), 31 + 31 * 24)
        self.assertEqual(self.imported(["1h"])["rows"], 0)
        self.assertEqual(klines.held(files.open_market(self.profile, "reader"), None, JAN),
                         {"BTCUSDT": {"1d": day_ms(FEB) - DAY, "1h": day_ms(FEB) - self.HOUR}})

    def test_a_contract_refused_for_its_own_data_leaves_the_others_imported(self):
        """One contract whose klines contradict its minutes kept every contract after it out of the month."""
        gather, asked = klines.gather, []

        def stopping(codes):
            def one(market, month, cache, symbol, *rest):
                asked.append(symbol)
                if symbol in codes:
                    raise refuse(codes[symbol], f"{symbol} is refused")
                return gather(market, month, cache, symbol, *rest)
            with serving(self.found), patch.object(klines, "gather", one):
                return refused(klines.import_month, self.profile, JAN, self.cache, ["1d"], ["AAAUSDT", "BTCUSDT", "CCCUSDT"], lambda line: None)
        caught = stopping({"AAAUSDT": "SOURCE_UNREACHABLE"})
        self.assertEqual((caught.code, asked), ("SOURCE_UNREACHABLE", ["AAAUSDT"]), "a source that is down is not asked for the rest")
        caught = stopping({"AAAUSDT": "SOURCE_CONFLICT", "CCCUSDT": "SOURCE_UNREACHABLE"})
        self.assertEqual((caught.code, caught.message), ("SOURCE_UNREACHABLE", "CCCUSDT: CCCUSDT is refused; refused too: AAAUSDT: "
                                                         "SOURCE_CONFLICT: AAAUSDT is refused; written meanwhile: BTCUSDT"))
        self.assertEqual(len(rows(self.profile, "kline", ["BTCUSDT"])["ts_open"]), 31)
        caught = stopping({"AAAUSDT": "SOURCE_CONFLICT", "CCCUSDT": "SOURCE_SHAPE"})
        self.assertEqual((caught.code, caught.message), ("SOURCE_CONFLICT", "AAAUSDT: AAAUSDT is refused; refused too: CCCUSDT: "
                                                         "SOURCE_SHAPE: CCCUSDT is refused"))

    def test_klines_no_source_declares_are_exported_and_stay_out_of_the_input_identity(self):
        """#6591: the first 5m of a market changed the identity of every registration and control."""
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", native(self.minutes, 300_000), "5m")
        window = {"start": ns(JAN) + 2 * DAY * 10**6, "trade_start": ns(JAN) + 2 * DAY * 10**6, "end": ns(JAN) + 4 * DAY * 10**6}

        forged(self.profile, "universe_month", JAN, rows={"universe_rule": [universe.RULE], "month": [JAN], "symbol": ["BTCUSDT"]})

        def identity(tracks, *declared):
            asked = []
            made = inputs.market_inputs({**self.profile, "name": "m"}, None, window, {"symbols": ["BTCUSDT"]}, None, True,
                                        klines=lambda: asked.append(1) or declared, tracks=tracks)
            inputs.cleanup(made)
            return made["identity"]["export_content_sha256"], made["export_bytes_sha256"], len(asked)
        self.imported(["1h"])
        before = {tracks: identity(tracks) for tracks in ((), ("kline_flow",))}
        self.imported(["5m"])
        for tracks, (content, raw, asked) in before.items():
            with self.subTest(tracks=tracks):
                self.assertEqual(asked, 0, "the sources are read only for an export that holds such klines")
                after = identity(tracks)
                self.assertEqual((after[0], after[2]), (content, 1))
                self.assertNotEqual(after[1], raw, "they are exported all the same")
                self.assertNotEqual(identity(tracks, "5m")[0], content)
        self.imported(["1d"])
        self.assertNotEqual(identity(())[0], before[()][0], "an interval every market keeps stays in it")

    def test_a_month_no_contract_holds_an_interval_of_to_its_end_is_not_imported_yet(self):
        """A replay traded on without the klines of months a market built anew had not imported yet."""
        market = files.open_market(self.profile, "reader")

        def unimported(day="2025-01-31", end=None, symbols=("BTCUSDT",)):
            return klines.unimported(market, day, end or day_ms(FEB), ("1h", "1d"), symbols)
        self.assertEqual(unimported(), {"1h": [JAN], "1d": [JAN]})
        seed_klines(self.profile, "BTCUSDT", [date(2025, 1, day) for day in range(1, 31)])
        self.assertEqual(unimported(), {"1h": [JAN], "1d": [JAN]}, "the 31st is still to come")
        self.assertEqual(unimported("2025-01-30"), {"1h": [JAN]}, "nor asked for at an earlier market day")
        self.assertEqual(unimported(end=day_ms(FEB) - 1), {"1h": [JAN]}, "or a window that ends before its close")
        seed_klines(self.profile, "ETHUSDT", [date(2025, 1, 31)])
        self.assertEqual(unimported(), {"1h": [JAN]}, "BTCUSDT's was refused at the import others passed")
        opens = np.arange(day_ms(JAN), day_ms(date(2025, 1, 2)), 60_000)
        seed(self.profile, month="2025-01", through="2025-02-01", terms=[], members=[(JAN, "BTCUSDT"), (JAN, "NEWUSDT")], bars={("NEWUSDT", "LAST"): {
            "ts_open": opens, **{name: np.full(len(opens), 10**10) for name in ("open", "high", "low", "close")}, "volume": np.ones(len(opens), np.int64)}})
        self.assertEqual(unimported(), {"1h": [JAN]})
        self.assertEqual(unimported(symbols=("BTCUSDT", "NEWUSDT")), {"1h": [JAN], "1d": [JAN]}, "an import stopped before NEWUSDT")

    def test_a_month_whose_minutes_stop_early_is_imported_with_their_last_kline(self):
        profile = directory(self.addCleanup)
        opens, price = np.arange(day_ms(JAN), day_ms(date(2025, 1, 3)), 60_000), 100 * 10**8
        seed(profile, month="2025-01", through="2025-02-01", terms=[], bars={("OLDUSDT", "LAST"): {
            "ts_open": opens, **{name: np.full(len(opens), price) for name in ("open", "high", "low", "close")}, "volume": np.ones(len(opens), np.int64)}})
        market = files.open_market(profile, "reader")
        for days, due in (([1], {"1d": [JAN]}), ([2], {})):
            seed_klines(profile, "OLDUSDT", [date(2025, 1, day) for day in days])
            self.assertEqual(klines.unimported(market, "2025-01-31", day_ms(FEB), ("1d",), ("OLDUSDT",)), due)
        seed(profile, month="2025-01", through="2025-02-01", terms=[], members=[(JAN, "GONEUSDT")], bars={("GONEUSDT", "LAST"): {
            "ts_open": opens[:10], **{name: np.full(10, price) for name in ("open", "high", "low", "close")}, "volume": np.ones(10, np.int64)}})
        self.assertEqual(klines.unimported(market, "2025-01-31", day_ms(FEB), ("1d",), ("GONEUSDT",)), {}, "no day of it closed")

    def test_export_gives_each_kline_its_trades_and_taker_buys_only_on_request(self):
        """engine.flow reads them as Nautilus's own type, each beside its exported bar with that bar's values."""
        from nautilus_trader.persistence import ParquetDataCatalog
        from engine import flow as engine_flow
        self.imported(["1h", "1d"])
        low, high = (day_ms(JAN) + 2 * DAY) * 10**6, (day_ms(JAN) + 4 * DAY) * 10**6
        cache = Path(self.cache)
        given, plain = (export.export_catalogs(self.profile, None, ["BTCUSDT"], low, high, fresh=True, root=cache, workers=1,
                                               tracks=tracks) for tracks in (("kline_flow",), ()))
        counts = given["receipts"]["BTCUSDT"]["pieces"][0]["counts"]
        self.assertNotIn("kline_flow", plain["receipts"]["BTCUSDT"]["pieces"][0]["counts"])
        self.assertFalse(list(Path(plain["root"]).rglob("binance_bars")))
        path = Path(given["root"]) / "BTCUSDT"
        row, total = {"catalog_path": str(path)}, 0
        for period in ("1-HOUR", "1-DAY"):
            kind = f"BTCUSDT-PERP.BINANCE-{period}-LAST-EXTERNAL"
            bars = ParquetDataCatalog(str(path)).query_bars([kind])
            found = engine_flow.history(row, kind, 0, 2**62)
            total += len(found)
            self.assertEqual([[str(getattr(item, name)) for name in ("bar_type", "volume", "ts_event", "ts_init")] for item in bars],
                             [[str(getattr(item.data, name)) for name in ("bar_type", "volume", "ts_event", "ts_init")]
                              for item in found])
            for name in ("open", "high", "low", "close"):
                self.assertEqual([getattr(item, name).as_decimal() for item in bars],
                                 [getattr(item.data, name).as_decimal() for item in found])
            stored = {at: rest for interval, at, *rest in self.flows() if interval == {"1-HOUR": "1h", "1-DAY": "1d"}[period]}
            step = self.HOUR if period == "1-HOUR" else DAY
            for item in found:
                count, quote, taker, taker_quote = stored[item.data.ts_event // 10**6 + 1 - step]
                self.assertEqual((item.data.count, Decimal(item.data.quote_volume), Decimal(item.data.taker_buy_quote_volume)),
                                 (count, quote, taker_quote))
                self.assertLess(abs(Decimal(taker) / 10000 - Decimal(str(item.data.taker_buy_base_volume))), Decimal("0.001"))
            self.assertEqual(engine_flow.stamps(row, kind, 0, 2**62), [item.data.ts_event for item in found])
        self.assertEqual((counts["kline_flow"], total > 48), (total, True))

    def test_a_kline_whose_price_differs_from_the_stored_minutes_is_rests_or_refused(self):
        wrong = native(self.minutes, DAY)
        wrong[3] = (wrong[3][0], wrong[3][1], "200.00", *wrong[3][3:])  # another high
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", wrong, "1d")
        assert_refused(self, "SOURCE_CONFLICT", self.imported, ["1d"])  # REST holds no kline
        self.assertEqual(rows(self.profile, "kline", ["BTCUSDT"])["ts_open"].to_pylist(), [])
        moved = [(*row[:2], "201.00", *row[3:]) if row[0] == day_ms(JAN) + 3 * DAY + 60_000 else row
                 for row in self.minutes]
        # #5095: on Binance incident days the archive kline holds a placeholder. REST's is stored, which Paper's and
        # Live's warm-up reads, and counted when, built from part of the trades, it differs from the minutes too.
        self.found.rest[("LAST", "BTCUSDT")] = moved
        reading = self.imported(["1d"])["per_symbol"]["BTCUSDT"]["intervals"]["1d"]
        self.assertEqual((reading["rows"], reading["source_rows"], reading["unlike_minutes"], reading["checked"]),
                         (31, {"monthly": 30, "daily": 0, "rest": 1}, 1, 30))  # #5126: each kline counted once
        self.assertEqual(rows(self.profile, "kline", ["BTCUSDT"])["high"].to_pylist()[3], 201 * 10**8)
        # #5187: the day is read again from what is stored, after the import's output is gone.
        found = coverage.diagnose_coverage(self.profile, None, ["BTCUSDT"], "2025-01-02T00:00:00Z",
                                           "2025-02-01T00:00:00Z", None, with_klines=True)["coverage"][0]["klines"]
        self.assertEqual(found, {"intervals": {"1d": {"rows": 29}},  # 2025-01-02 through the market day 2025-01-30
                                 "unlike_minutes": [{"day": "2025-01-04", "intervals": {"1d": 1}}], "volume_short": []})

    def test_a_kline_holding_less_volume_than_its_minutes_is_stored_counted_and_listed_by_day(self):
        """#6231: on Binance incident days the archive's volume, and REST's too, can be short; only the reader decides."""
        for interval, step, short in (("1d", DAY, {3: "0.4", 5: "0.991"}), ("1h", self.HOUR, {3 * 24: "0.25"})):
            given = native(self.minutes, step)
            for at, share in short.items():
                given[at] = (*given[at][:5], str(Decimal(given[at][5]) * Decimal(share)), *given[at][6:])
            self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", given, interval)
        readings = self.imported(["1h", "1d"])["per_symbol"]["BTCUSDT"]["intervals"]
        self.assertEqual({name: (item["rows"], item["checked"], item["volume_short"]) for name, item in readings.items()},
                         {"1h": (744, 744, 1), "1d": (31, 31, 1)})  # 0.9% short is not reported
        self.assertEqual(rows(self.profile, "kline", ["BTCUSDT"])["volume"].to_pylist()[3], 1440 * 15000 * 4 // 10)
        found = coverage.diagnose_coverage(self.profile, None, ["BTCUSDT"], "2025-01-01T00:00:00Z",
                                           "2025-02-01T00:00:00Z", None, with_klines=True)["coverage"][0]["klines"]
        self.assertEqual((found["unlike_minutes"], found["volume_short"]),
                         ([], [{"day": "2025-01-04", "intervals": {"1h": 1, "1d": 1}, "least": 0.25}]))

    def shortened(self, at: int, share: str = "0.4") -> None:
        """The archive's 1d kline `at` holds `share` of its volume."""
        given = native(self.minutes, DAY)
        given[at] = (*given[at][:5], str(Decimal(given[at][5]) * Decimal(share)), *given[at][6:])
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", given, "1d")

    def test_a_kline_short_of_volume_is_rests_when_rest_holds_the_minutes_volume_at_the_same_prices(self):
        """#6231; the owner, 2026-12-24. A held month is repaired by importing it again, taker buys included."""
        self.shortened(3)
        held = lambda: rows(self.profile, "kline", ["BTCUSDT"])["volume"].to_pylist()[3]
        whole, short = 1440 * 15000, 1440 * 15000 * 4 // 10
        day = day_ms(JAN) + 3 * DAY
        for case, change in {"no kline": None, "as short": lambda row: (*row[:5], "0.6", *row[6:]),
                             "another high": lambda row: (*row[:2], "300.00", *row[3:]),
                             "2% more": lambda row: (*row[:5], "1.53", *row[6:])}.items():
            with self.subTest(case):
                self.found.rest[("LAST", "BTCUSDT")] = [] if change is None else [
                    change(row) if day <= row[0] < day + DAY else row for row in self.minutes]
                reading = self.imported(["1d"])["per_symbol"]["BTCUSDT"]["intervals"]["1d"]
                self.assertEqual((held(), reading["volume_replaced"], reading["volume_short"]), (short, 0, 1))
        self.assertNotIn(day, [row[1] for row in self.flows() if row[3] == whole])
        self.found.rest[("LAST", "BTCUSDT")] = self.minutes
        reading = self.imported(["1d"])["per_symbol"]["BTCUSDT"]["intervals"]["1d"]
        self.assertEqual((held(), reading["volume_replaced"], reading["volume_short"], reading["rows"], reading["source_rows"]),
                         (whole, 1, 0, 0, {"monthly": 30, "daily": 0, "rest": 1}))
        self.assertEqual(self.flows(), self.given(DAY, "1d"))

    def flows(self) -> list[tuple]:
        """(interval, open, trades, quote volume, taker buys, their quote volume) as stored."""
        table = rows(self.profile, "kline_flow", ["BTCUSDT"])
        return list(zip(*(table[name].to_pylist() for name in ("interval", "ts_open", "count", "quote_volume",
                                                              "taker_buy_volume", "taker_buy_quote_volume")), strict=True))

    def given(self, step: int, interval: str, minute_rows=None) -> list[tuple]:
        return [(interval, row[0], 1, Decimal(row[5]) * Decimal(row[4]), int(Decimal(row[5]) * 2500),
                 Decimal(row[5]) * Decimal(row[4]) / 4) for row in native(minute_rows or self.minutes, step)]

    def test_each_kline_keeps_the_trades_and_taker_buys_of_the_row_it_is(self):
        self.imported(["1d"])
        self.assertEqual(self.flows(), self.given(DAY, "1d"))
        self.imported(["1h"])
        self.assertEqual(self.flows(), self.given(DAY, "1d") + self.given(self.HOUR, "1h"))
        # A market that holds the klines only (imported before the table was) is due and fills it, its klines untouched.
        root = Path(self.profile["root"])
        kline = root / "kline" / "2025-01.parquet"
        before = kline.read_bytes()
        (root / "kline_flow" / "2025-01.parquet").unlink()
        market = files.open_market(self.profile, "reader")
        self.assertEqual(kline_flow.due(market, JAN), {"BTCUSDT": ["1d", "1h"]})
        self.assertEqual(kline_flow.import_month(files.open_market(self.profile, "import"), JAN, self.cache, {"BTCUSDT": ["1h"]}, lambda line: None)["BTCUSDT"]["rows"], 744)
        self.assertEqual(kline_flow.due(market, JAN), {"BTCUSDT": ["1d"]})
        self.assertEqual(self.imported(["1h", "1d"])["rows"], 0)
        self.assertEqual(self.flows(), self.given(DAY, "1d") + self.given(self.HOUR, "1h"))
        self.assertEqual((kline.read_bytes(), kline_flow.due(market, JAN)), (before, {}))

    def test_a_kline_that_is_rests_keeps_rests_trades_and_taker_buys(self):
        wrong = native(self.minutes, DAY)
        wrong[3] = (*wrong[3][:2], "200.00", *wrong[3][3:5], "7.0", *wrong[3][6:])
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", wrong, "1d")
        self.found.rest[("LAST", "BTCUSDT")] = self.minutes
        self.imported(["1d"])
        self.assertEqual(self.flows(), self.given(DAY, "1d"))

    def test_a_kline_without_a_sound_source_row_costs_only_its_own_flow(self):
        """UNFIUSDT 1h 2023-11-30T12:00Z: the archive gives more taker buys than volume; REST's row is another kline."""
        whole, true = native(self.minutes, DAY), flow
        broken = [*whole[:3], (*whole[3][:5], "10.0", *whole[3][6:]), *whole[4:]]
        self.found.rest[("LAST", "BTCUSDT")] = [(*row[:5], "0.6", *row[6:]) if whole[3][0] <= row[0] < whole[4][0] else row
                                                for row in self.minutes]  # short of the minutes too
        for case, given in {"more taker buys than volume": lambda row: true(whole[3]),
                            "taker quote above quote volume": lambda row: (*true(row)[:3], "999999999"),
                            "nine decimals": lambda row: ("1.123456789", *true(row)[1:]),
                            "nineteen decimals": lambda row: ("1.1234567890123456789", *true(row)[1:]),
                            "no quote volume": lambda row: ("", *true(row)[1:])}.items():
            with self.subTest(case):
                for table in ("kline", "kline_flow"):
                    (Path(self.profile["root"]) / table / "2025-01.parquet").unlink(missing_ok=True)
                shutil.rmtree(self.cache, ignore_errors=True)
                with patch("tests.market.exchange.flow", lambda row, given=given: given(row) if row[0] == whole[3][0] else true(row)):
                    self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", broken, "1d")
                found = self.imported(["1h", "1d"])["per_symbol"]["BTCUSDT"]
                self.assertEqual((found["intervals"]["1d"]["rows"], found["flow"]["rows"], list(found["flow"]["refused"])),
                                 (31, 744 + 30, ["1d"]))
                self.assertEqual(self.flows(), [row for row in self.given(DAY, "1d") if row[1] != whole[3][0]]
                                 + self.given(self.HOUR, "1h"))
                self.assertEqual(kline_flow.due(files.open_market(self.profile, "reader"), JAN), {"BTCUSDT": ["1d"]})

    def test_a_kline_whose_archive_gives_an_unsound_value_takes_rests(self):
        whole, true = native(self.minutes, DAY), flow
        self.found.rest[("LAST", "BTCUSDT")] = self.minutes
        with patch("tests.market.exchange.flow", lambda row: ("1.123456789", *true(row)[1:]) if row[0] == whole[3][0] else true(row)):
            self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", whole, "1d")
        self.assertEqual(self.imported(["1d"])["per_symbol"]["BTCUSDT"]["flow"]["refused"], {})
        self.assertEqual(self.flows(), self.given(DAY, "1d"))

    def test_one_unsound_value_costs_only_its_own_kline_and_a_row_given_twice_counts_once(self):
        hours, true = native(self.minutes, self.HOUR), flow
        with patch("tests.market.exchange.flow", lambda row: ("1.123456789", *true(row)[1:]) if row[0] == hours[30][0] else true(row)):
            self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", [*hours[:5], hours[4], *hours[5:]], "1h")
            found = self.imported(["1h"])["per_symbol"]["BTCUSDT"]["flow"]
        self.assertEqual((found["rows"], list(found["refused"])), (743, ["1h"]))
        self.assertEqual(self.flows(), [row for row in self.given(self.HOUR, "1h") if row[1] != hours[30][0]])

    def test_the_backfill_reads_its_sources_without_the_import_lock_and_again_when_the_klines_changed(self):
        self.imported(["1d"])
        file = Path(self.profile["root"]) / "kline_flow" / "2025-01.parquet"
        file.unlink()
        given, reads = kline_flow._given, []

        def slow(*args):
            reads.append(args[2])
            if len(reads) == 1:
                self.imported(["1h"])  # another import takes the lock meanwhile
            return given(*args)
        with patch.object(kline_flow, "_given", slow):
            found = kline_flow.import_month(files.open_market(self.profile, "import"), JAN, self.cache, {"BTCUSDT": ["1d"]}, lambda line: None)["BTCUSDT"]
        self.assertEqual((found["rows"], reads.count("1d")), (31, 2))
        self.assertEqual(self.flows(), self.given(DAY, "1d") + self.given(self.HOUR, "1h"))

    def test_a_restated_klines_row_goes_until_its_source_is_read_again(self):
        self.imported(["1h", "1d"])
        market, day = files.open_market(self.profile, "import"), day_ms(JAN) + 3 * DAY
        with files.lock(market):
            files.place(market, kline_flow.without(market, JAN, {"BTCUSDT": {"1d": [day]}}))
        self.assertEqual(kline_flow.due(market, JAN), {"BTCUSDT": ["1d"]})
        self.assertEqual(self.flows(), [row for row in self.given(DAY, "1d") if row[1] != day] + self.given(self.HOUR, "1h"))
        self.imported(["1d"])
        self.assertEqual(self.flows(), self.given(DAY, "1d") + self.given(self.HOUR, "1h"))

    def test_an_unreachable_source_leaves_the_klines_and_the_flow_due(self):
        with patch.object(kline_flow, "_given", side_effect=refuse("SOURCE_UNREACHABLE", "down")):
            found = self.imported(["1d"])["per_symbol"]["BTCUSDT"]
        self.assertEqual((found["rows"], found["flow"]["rows"]), (31, 0))
        self.assertEqual(kline_flow.due(files.open_market(self.profile, "reader"), JAN), {"BTCUSDT": ["1d"]})

    def test_a_flow_not_written_for_another_imports_lock_fails_no_import_of_its_klines(self):
        with patch.object(kline_flow, "write", side_effect=refuse("CONCURRENT_IMPORT", "held")):
            found = self.imported(["1d"])["per_symbol"]["BTCUSDT"]
        self.assertEqual((found["rows"], found["flow"]), (31, {"rows": 0, "quote_outside": 0, "refused": {"1d": "CONCURRENT_IMPORT: held"}}))

    def test_stored_klines_the_sources_now_contradict_refuse_the_import(self):
        self.imported(["1d"])
        wrong = native(self.minutes, DAY)
        wrong[0] = (*wrong[0][:5], "9.0", *wrong[0][6:])
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", wrong, "1d")
        shutil.rmtree(self.cache / "data", ignore_errors=True)
        for path in self.cache.rglob("*"):
            if path.is_file():
                path.unlink()
        assert_refused(self, "MONTH_EXISTS", self.imported, ["1d"])

    def test_a_kline_appearing_inside_the_stored_ones_refuses_the_import(self):
        """#5520: as for the minutes (store._compare_bars), nothing is added inside the klines a month holds."""
        whole = native(self.minutes, DAY)
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", whole[:3] + whole[4:], "1d")
        self.assertEqual(self.imported(["1d"])["rows"], 30)
        self.found.klines("monthly", "LAST", "BTCUSDT", "2025-01", whole, "1d")
        for path in self.cache.rglob("*"):
            if path.is_file():
                path.unlink()
        assert_refused(self, "MONTH_EXISTS", self.imported, ["1d"])
        self.assertEqual(len(rows(self.profile, "kline", ["BTCUSDT"])["ts_open"]), 30)

    def test_no_minutes_and_unknown_intervals_are_refused(self):
        assert_refused(self, "BARS_NOT_HELD", self.imported, ["1d"], FEB)
        for intervals in (["1m"], ["1w"], ["1d", "1d"], []):
            assert_refused(self, "USAGE_ERROR", self.imported, intervals)

    def test_an_interval_with_no_whole_bucket_still_reports_source_rows(self):
        """#5109: early in a month, 1d has no whole bucket yet while 1h does; both readings carry `source_rows`."""
        early = [(*row[:5], "1.5", *row[6:]) for row in minutes(day_ms(FEB), day_ms(FEB) + 2 * self.HOUR)]
        found = Exchange(server_time=day_ms(FEB) + 2 * self.HOUR)
        found.contract("BTCUSDT", onboard=day_ms(JAN))
        found.rest[("LAST", "BTCUSDT")] = early
        found.rest[("MARK", "BTCUSDT")] = minutes(day_ms(FEB), day_ms(FEB) + 2 * self.HOUR, mark=True)
        found.klines("daily", "LAST", "BTCUSDT", "2025-02-01", native(early, self.HOUR), "1h")
        with serving(found):
            store.import_month(self.profile, FEB, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
            report = klines.import_month(self.profile, FEB, self.cache, ["1d", "1h"], ["BTCUSDT"],
                                         log=lambda line: None)["per_symbol"]["BTCUSDT"]["intervals"]
        self.assertEqual(report["1d"], {"rows": 0, "checked": 0, "unchecked": 0, "without_minutes": 0,
                                        "missing": 0, "unlike_minutes": 0, "volume_replaced": 0, "volume_short": 0,
                                        "source_rows": {"monthly": 0, "daily": 0, "rest": 0}})
        self.assertEqual((report["1h"]["rows"], report["1h"]["source_rows"]),
                         (2, {"monthly": 0, "daily": 2, "rest": 0}))

    def test_a_window_no_kline_archive_holds_yet_is_rests(self):
        """#5121: early in a month no archive of the interval is out yet; REST gives its klines."""
        early = [(*row[:5], "1.5", *row[6:]) for row in minutes(day_ms(FEB), day_ms(FEB) + 2 * self.HOUR)]
        found = Exchange(server_time=day_ms(FEB) + 2 * self.HOUR)
        found.contract("BTCUSDT", onboard=day_ms(JAN))
        found.rest[("LAST", "BTCUSDT")] = early
        found.rest[("MARK", "BTCUSDT")] = minutes(day_ms(FEB), day_ms(FEB) + 2 * self.HOUR, mark=True)
        with serving(found):
            store.import_month(self.profile, FEB, self.cache, 1, ["BTCUSDT"], log=lambda line: None)
            report = klines.import_month(self.profile, FEB, self.cache, ["1h"], ["BTCUSDT"],
                                         log=lambda line: None)["per_symbol"]["BTCUSDT"]["intervals"]["1h"]
        self.assertEqual((report["rows"], report["checked"], report["source_rows"]),
                         (2, 2, {"monthly": 0, "daily": 0, "rest": 2}))


class NoSourceTests(unittest.TestCase):
    def test_a_month_no_source_holds_asks_no_source_but_its_monthly_archives(self):
        """NEWUSDT onboards after January; RELUSDT was relisted after it, but its January archives are imported;
        GONEUSDT left exchangeInfo before January."""
        found = Exchange(server_time=day_ms(FEB))
        for symbol in ("BTCUSDT", "NEWUSDT", "RELUSDT"):
            found.contract(symbol, onboard=day_ms(date(2025, 2, 10)) if symbol != "BTCUSDT" else day_ms(JAN))
        for symbol in ("BTCUSDT", "RELUSDT"):
            found.klines("monthly", "LAST", symbol, "2025-01", minutes(day_ms(JAN), day_ms(FEB)))
            found.klines("monthly", "MARK", symbol, "2025-01", minutes(day_ms(JAN), day_ms(FEB), mark=True))
            found.funding_month(symbol, "2025-01", [(at + 3, "0.0001") for at in range(day_ms(JAN), day_ms(FEB),
                                                                                         EIGHT_HOURS)])
        profile, cache = directory(self.addCleanup), Path(tempfile.mkdtemp(prefix="market-cache-"))
        self.addCleanup(shutil.rmtree, cache, True)
        with serving(found):
            result = store.import_month(profile, JAN, cache, 1, ["BTCUSDT", "GONEUSDT", "NEWUSDT", "RELUSDT"],
                                        log=lambda line: None)
        self.assertEqual({symbol: sum(item["bars"].values()) for symbol, item in result["per_symbol"].items()},
                         {"BTCUSDT": 2 * 31 * 1440, "GONEUSDT": 0, "NEWUSDT": 0, "RELUSDT": 2 * 31 * 1440})
        asked = [url for url in found.requests if "GONEUSDT" in url or "NEWUSDT" in url]
        self.assertTrue(asked)
        self.assertEqual([url for url in asked if url.startswith(sources.REST) or "/daily/" in url], [])


class BackfillTests(unittest.TestCase):
    """The month just before the earliest stored one, imported after the fact: the stored months untouched, and the
    rows the forward import from that month gives."""

    SCOPE = ["BBBUSDT", "BTCDOMUSDT", "BTCUSDT", "CCCUSDT", "USDCUSDT"]
    TABLES = ("bar", "funding", "universe_month")

    @classmethod
    def setUpClass(cls):
        cls.cache = tempdir(cls.addClassCleanup, prefix="market-cache-")
        cls.exchange = exchange()
        cls.forward = directory(cls.addClassCleanup)
        cls.backfilled = directory(cls.addClassCleanup)
        with serving(cls.exchange):
            for month in (JAN, FEB, MAR):
                cls.imported(cls.forward, month)
            cls.feb = cls.imported(cls.backfilled, FEB)
            cls.stored = (Path(cls.backfilled["root"]) / "bar" / "2025-02.parquet").read_bytes()
            cls.jan = cls.imported(cls.backfilled, JAN)
            cls.mar = cls.imported(cls.backfilled, MAR)

    @classmethod
    def imported(cls, profile: dict, month: date, scope=None) -> dict:
        return store.import_month(profile, month, cls.cache, 1, scope or cls.SCOPE, log=lambda line: None)

    def refused(self, code: str, profile: dict, month: date, scope=None) -> Refusal:
        before = stamps(profile)
        with serving(self.exchange):
            caught = refused(self.imported, profile, month, scope)
        self.assertEqual(caught.code, code, caught.message)
        self.assertEqual(stamps(profile), before)
        return caught

    def market(self, *months: date) -> dict:
        profile = directory(self.addCleanup)
        with serving(self.exchange):
            for month in months:
                self.imported(profile, month)
        return profile

    def test_a_backfill_ends_where_the_forward_import_does(self):
        for table in self.TABLES:
            with self.subTest(table=table):
                self.assertTrue(rows(self.backfilled, table).equals(rows(self.forward, table)))
        terms = [rows(profile, "instrument").drop_columns(["observed_at"])  # equal but for when they were observed
                 for profile in (self.backfilled, self.forward)]
        self.assertTrue(terms[0].equals(terms[1]))
        self.assertEqual(self.jan["universe_members"], [])  # the new first month
        self.assertEqual(self.jan["universe_filled"], {"2025-02": ["BTCUSDT", "CCCUSDT"]})
        self.assertEqual(self.jan["rows"], 2 * (31 * 1440 + 12 * 1440 + 31 * 1440))
        self.assertEqual(self.mar["universe_members"], ["BBBUSDT", "BTCUSDT"])
        self.assertEqual(sorted(set(rows(self.backfilled, "universe_month")["month"].to_pylist())), [FEB, MAR])

    def test_the_stored_months_stay_as_they_were(self):
        self.assertEqual((self.feb["universe_members"], self.feb["market_day"]), ([], date(2025, 2, 27).isoformat()))
        self.assertEqual((Path(self.backfilled["root"]) / "bar" / "2025-02.parquet").read_bytes(), self.stored)

    def test_months_extend_only_at_either_end(self):
        self.refused("MONTH_EXISTS", self.backfilled, JAN)
        self.refused("MONTH_INVALID", self.backfilled, date(2024, 11, 1))  # a month left out
        later = self.market(MAR)
        self.refused("MONTH_INVALID", later, JAN)

    def test_a_backfill_refuses_funding_other_than_it_computes(self):
        profile = self.market(FEB)
        forged(profile, "funding", JAN, rows={"symbol": ["BTCUSDT"], "funding_time": [day_ms(JAN) + 3],
                                              "rate": [Decimal("0.0002")]})
        failed = self.refused("MONTH_EXISTS", profile, JAN)
        self.assertEqual(failed.missing, ("2025-01", "BTCUSDT"))
        # A part of them differs too.
        forged(profile, "funding", JAN, rows={"symbol": ["BTCUSDT"], "funding_time": [day_ms(JAN) + 3],
                                              "rate": [Decimal("0.0001")]})
        self.assertEqual(self.refused("MONTH_EXISTS", profile, JAN).missing[0], "2025-01")

    def test_a_backfill_that_crashed_before_its_bars_goes_on_over_the_same_funding(self):
        profile = self.market(FEB)
        with serving(self.exchange):
            self.imported(profile, JAN)
        whole = {table: rows(profile, table) for table in self.TABLES}
        (Path(profile["root"]) / "bar" / "2025-01.parquet").unlink()  # the funding renamed into place, the bars not
        with serving(self.exchange):
            self.imported(profile, JAN)
        for table, found in whole.items():
            with self.subTest(table=table):
                self.assertTrue(rows(profile, table).equals(found))

    def test_a_month_holding_a_bar_row_is_refused_over_the_same_funding(self):
        profile = self.market(FEB)
        with serving(self.exchange):
            self.imported(profile, JAN)
        bars = Path(profile["root"]) / "bar" / "2025-01.parquet"
        pq.write_table(pq.read_table(bars).slice(0, 1), bars)
        self.refused("MONTH_INVALID", profile, JAN)  # stored bars make it no month before the earliest

    def test_a_backfill_compares_the_members_a_month_already_holds(self):
        expected = rows(self.forward, "universe_month", None, day_ms(FEB), day_ms(MAR))["symbol"].to_pylist()
        profile = self.market(FEB, MAR)
        forged(profile, "universe_month", FEB, rows={"universe_rule": [universe.RULE] * len(expected),
                                                     "month": [FEB] * len(expected), "symbol": expected})
        with serving(self.exchange):
            done = self.imported(profile, JAN)  # members back from the public copy: the same, so it passes
        self.assertEqual(done["universe_filled"], {"2025-02": [], "2025-03": ["BBBUSDT", "BTCUSDT"]})
        other = self.market(FEB, MAR)
        forged(other, "universe_month", FEB, rows={"universe_rule": [universe.RULE], "month": [FEB], "symbol": ["BTCUSDT"]})
        self.refused("UNIVERSE_CHANGED", other, JAN)


class RecoveryTests(unittest.TestCase):
    """A lost directory imported again from the sources: given the same terms, every row comes back."""

    def test_a_directory_imported_again_with_the_same_terms_equals_the_original(self):
        cache = tempdir(self.addCleanup, prefix="market-cache-")
        scope = ["BBBUSDT", "BTCUSDT", "CCCUSDT"]
        original, rebuilt = directory(self.addCleanup), directory(self.addCleanup)
        found = exchange()
        with serving(found):
            for month in (JAN, FEB, MAR):
                store.import_month(original, month, cache, 1, scope, log=lambda line: None)
            shutil.copy(Path(original["root"]) / "instrument.parquet", Path(rebuilt["root"]) / "instrument.parquet")
            for month in (JAN, FEB, MAR):
                done = store.import_month(rebuilt, month, cache, 1, scope, log=lambda line: None)
                self.assertEqual(done["instruments_appended"], 0)
        for table in ("bar", "funding", "universe_month", "instrument"):
            with self.subTest(table=table):
                self.assertTrue(rows(original, table).equals(rows(rebuilt, table)))


    def test_contracts_added_to_imported_months_give_the_rows_of_one_import_of_all(self):
        """#5841: contracts added to the bar list after their months were imported get each month's rows, and the
        members of the months after it, that importing every contract at once gives."""
        cache = tempdir(self.addCleanup, prefix="market-cache-")
        scope, quiet = ["BBBUSDT", "BTCUSDT", "CCCUSDT"], lambda line: None
        whole, added = directory(self.addCleanup), directory(self.addCleanup)
        with serving(exchange()):
            for month in (JAN, FEB, MAR):
                store.import_month(whole, month, cache, 1, scope, log=quiet)
                store.import_month(added, month, cache, 1, ["BTCUSDT"], log=quiet)
            done, member_months = [], []
            for month in (JAN, FEB, MAR):
                done.append(store.add_contracts(added, month, cache, ["BBBUSDT", "CCCUSDT"], 1, log=quiet))
                found, = coverage.diagnose_coverage(added, None, ["CCCUSDT"], "2025-01-01T00:00:00Z",
                                                    "2025-02-01T00:00:00Z", None)["coverage"]
                member_months.append(found["member_months"])
            assert_refused(self, "MONTH_EXISTS", store.add_contracts, added, MAR, cache, ["BBBUSDT"], 1, log=quiet)
            assert_refused(self, "MONTH_INVALID", store.add_contracts, added, APR, cache, ["BBBUSDT"], 1, log=quiet)
        self.assertEqual([found["universe_filled"] for found in done],
                         [{"2025-02": ["BTCUSDT", "CCCUSDT"]}, {"2025-03": ["BBBUSDT", "BTCUSDT"]}, {}])
        # CCCUSDT is a February member from January's addition on, a month of its data once February holds its bars.
        self.assertEqual(member_months, [[], ["2025-02-01"], ["2025-02-01"]])
        for table in ("bar", "funding", "universe_month"):
            with self.subTest(table=table):
                self.assertTrue(rows(whole, table).equals(rows(added, table)))
        # The terms as observed: the stand-in exchange's clock moves on with each request.
        self.assertTrue(rows(whole, "instrument").drop_columns("observed_at").equals(
            rows(added, "instrument").drop_columns("observed_at")))


def bars_of(times, high=None) -> dict:
    """One contract's LAST and MARK bars at 100.10 over the given minutes; LAST's highs may differ."""
    price = np.full(len(times), 10_010_000_000, dtype=np.int64)
    columns = {"ts_open": times, "open": price, "high": price if high is None else high, "low": price, "close": price,
               "volume": np.full(len(times), 10_000, dtype=np.int64)}
    return {("BTCUSDT", "LAST"): columns, ("BTCUSDT", "MARK"): {**columns, "volume": np.zeros(len(times), np.int64)}}


class EpisodeExportTests(unittest.TestCase):
    """What an exported episode takes from its window: the funding files it needs, and the price grid in force."""
    TERMS = {"size_increment": "0.001"}

    def setUp(self):
        self.profile = directory(self.addCleanup)
        self.temp = tempdir(self.addCleanup)

    def export(self, market_day: str, start_ms: int, end_ms: int, name: str) -> dict:
        return export.export_episode({"profile": self.profile, "market_day": market_day, "symbol": "BTCUSDT",
                                      "start_ns": start_ms * 10**6, "end_ns": end_ms * 10**6,
                                      "path": str(Path(self.temp) / name), "tracks": ()})

    def test_a_window_reaching_a_month_without_its_funding_file_is_refused(self):
        """Without the file the replay would settle no funding there and nothing else would notice."""
        eve = day_ms(FEB) - DAY  # 2025-01-31
        # January's settlements only: the import that would have written February's file is lost
        market_day = seed(self.profile, month="2025-01", through="2025-02-02",
                          terms=[("BTCUSDT", {"price_increment": "0.01", **self.TERMS})],
                          bars=bars_of(eve + np.arange(2 * 1440, dtype=np.int64) * MINUTE),
                          funding={"BTCUSDT": [(eve + EIGHT_HOURS * i, Decimal("0.0001")) for i in range(3)]},
                          members=[(JAN, "BTCUSDT"), (FEB, "BTCUSDT")])
        self.assertEqual(self.export(market_day, eve, day_ms(FEB), "feb")["pieces"][0]["counts"]["funding"], 3)
        caught = refused(self.export, market_day, eve, day_ms(FEB) + DAY, "later")
        self.assertEqual((caught.code, caught.missing), ("FUNDING_FILE_MISSING", ("funding/2025-02.parquet",)))

    def test_windows_from_one_start_share_a_grid_and_one_after_the_last_off_tick_minute_trades_on_the_tick(self):
        """The grid in force from the window's start at the market day, never a function of its end, as Paper and
        Live trade: BTCUSDT's older history holds minutes off today's 0.10 tick."""
        from nautilus_trader.persistence import ParquetDataCatalog
        start = day_ms(JAN)
        times = start + np.arange(2 * 1440, dtype=np.int64) * MINUTE
        off = np.full(len(times), 10_010_000_000, dtype=np.int64)
        off[1440 + 60] = 10_013_000_000  # 100.13 on the second day
        market_day = seed(self.profile, month="2025-01", through="2025-02-01",
                          terms=[("BTCUSDT", {"price_increment": "0.10", **self.TERMS})], bars=bars_of(times, off),
                          funding={"BTCUSDT": [(start + EIGHT_HOURS * i, Decimal("0.0001")) for i in range(6)]},
                          members=[(JAN, "BTCUSDT")])
        found = {}
        for name, first, last in (("first-day", start, start + DAY), ("both-days", start, start + 2 * DAY),
                                  ("after-the-off-minute", start + DAY + 120 * MINUTE, start + 2 * DAY)):
            piece, = self.export(market_day, first, last, name)["pieces"]
            made, = ParquetDataCatalog(str(Path(self.temp) / name)).instruments()
            found[name] = (piece["price_precision"], piece["price_precision_widened"], str(made.price_increment))
        self.assertEqual(found, {"first-day": (2, True, "0.01"), "both-days": (2, True, "0.01"),
                                 "after-the-off-minute": (2, False, "0.10")})

    def test_volumes_finer_than_todays_size_step_are_written_at_the_instruments_size_precision(self):
        """#5613: Nautilus's matching engine skips every bar whose volume precision differs from its instrument's,
        so ICPUSDT's 2021 minutes (volumes in hundredths, today's step 1) could never fill."""
        from nautilus_trader.persistence import ParquetDataCatalog
        start = day_ms(JAN)
        stored = bars_of(start + np.arange(1440, dtype=np.int64) * MINUTE)
        stored[("BTCUSDT", "LAST")]["volume"] = np.full(1440, 45_439_200, dtype=np.int64)  # 4543.92
        market_day = seed(self.profile, month="2025-01", through="2025-02-01",
                          terms=[("BTCUSDT", {"price_increment": "0.01", "size_increment": "1"})], bars=stored,
                          funding={"BTCUSDT": [(start + EIGHT_HOURS * i, Decimal("0.0001")) for i in range(3)]},
                          members=[(JAN, "BTCUSDT")])
        self.export(market_day, start, start + DAY, "coarse")
        catalog = ParquetDataCatalog(str(Path(self.temp) / "coarse"))
        made, = catalog.instruments()
        minutes = catalog.query_bars(["BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"])
        self.assertEqual({(str(bar.volume), bar.volume.precision) for bar in minutes}, {("4544", made.size_precision)})


class PlaceholderTests(unittest.TestCase):
    """#5096: a minute most liquid contracts' archives hold flat with zero volume is an incident's placeholder."""

    def setUp(self):
        few = patch.object(series, "MIN_LIQUID", 3)  # a cross-section of the few contracts these months list
        few.start()
        self.addCleanup(few.stop)
        reference = patch.object(series, "REFERENCE", frozenset({"AAAUSDT", "BTCUSDT", "DDDUSDT", "EEEUSDT"}))
        reference.start()
        self.addCleanup(reference.stop)

    def test_a_narrowed_import_reads_the_reference_contracts_alone_for_its_placeholders(self):
        """#5874: an import of BTCUSDT finds the placeholder minutes from the reference contracts and downloads no other
        contract's archives, so a narrowed import downloads about what it stores; its rows equal an import of every
        contract's."""
        found = Exchange(server_time=day_ms(FEB))
        incident = day_ms(date(2025, 1, 14)) + 13 * 60 * MINUTE
        for symbol in ("AAAUSDT", "BTCUSDT", "DDDUSDT", "ZZZUSDT"):  # ZZZUSDT: eligible, no reference contract
            found.contract(symbol)
            traded = [(*row[:5], "1.5", *row[6:]) for row in minutes(day_ms(JAN), day_ms(FEB))]
            found.klines("monthly", "LAST", symbol, "2025-01",
                         [(*row[:5], "0", *row[6:]) if row[0] == incident else row for row in traded])
            found.klines("monthly", "MARK", symbol, "2025-01", minutes(day_ms(JAN), day_ms(FEB), mark=True))
            found.funding_month(symbol, "2025-01", [(at + 3, "0.0001") for at in range(day_ms(JAN), day_ms(FEB),
                                                                                        EIGHT_HOURS)])
            found.rest[("LAST", symbol)] = [(*row[:5], "4.0", *row[6:]) if row[0] == incident else row
                                            for row in traded]
        cache = tempdir(self.addCleanup, prefix="market-cache-")
        alone, every = directory(self.addCleanup), directory(self.addCleanup)
        with serving(found):
            narrowed = store.import_month(alone, JAN, cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual(narrowed["source_rows"]["rest"], 3)  # the placeholder and its two neighbours
        self.assertEqual([url for url in found.requests if "ZZZUSDT" in url and url.startswith(sources.ARCHIVE)], [])
        with serving(found):
            store.import_month(every, JAN, tempdir(self.addCleanup, prefix="market-cache-"), 1, None,
                               log=lambda line: None)
        self.assertEqual(rows(alone, "bar", ["BTCUSDT"]), rows(every, "bar", ["BTCUSDT"]))

    def test_an_import_takes_a_placeholder_minute_of_every_contract_from_rest(self):
        found = Exchange(server_time=day_ms(FEB))
        incident = day_ms(date(2025, 1, 14)) + 13 * 60 * MINUTE
        symbols = ("AAAUSDT", "BTCUSDT", "DDDUSDT")
        for symbol in symbols:
            found.contract(symbol)
            traded = [(*row[:5], "1.5", *row[6:]) for row in minutes(day_ms(JAN), day_ms(FEB))]  # a trade a minute
            found.klines("monthly", "LAST", symbol, "2025-01",
                         [(*row[:5], "0", *row[6:]) if row[0] == incident else row for row in traded])
            found.klines("monthly", "MARK", symbol, "2025-01", minutes(day_ms(JAN), day_ms(FEB), mark=True))
            found.funding_month(symbol, "2025-01", [(at + 3, "0.0001") for at in range(day_ms(JAN), day_ms(FEB),
                                                                                        EIGHT_HOURS)])
            found.rest[("LAST", symbol)] = [(*row[:5], "4.0", *row[6:]) if row[0] == incident else row
                                            for row in traded]
        profile, cache = directory(self.addCleanup), tempdir(self.addCleanup, prefix="market-cache-")
        with serving(found):
            result = store.import_month(profile, JAN, cache, 1, list(symbols), log=lambda line: None)
        self.assertEqual(result["source_rows"]["rest"], 3 * 3)  # each contract: the placeholder and its two neighbours
        held = rows(profile, "bar", list(symbols), incident, incident + MINUTE)
        self.assertEqual([(row["price_type"], row["volume"]) for row in held.to_pylist()],
                         [("LAST", 40_000), ("MARK", 0)] * 3)
        alone = directory(self.addCleanup)  # #5131: one contract's import reads the month's members for them
        with serving(found):
            store.import_month(alone, JAN, cache, 1, ["BTCUSDT"], log=lambda line: None)
        self.assertEqual(rows(alone, "bar", ["BTCUSDT"]), rows(profile, "bar", ["BTCUSDT"]))
        self.assertEqual(result["placeholders_unsettled"], 0)
        found.rest[("LAST", "DDDUSDT")] = []  # #5132: REST answers nothing; the archive's placeholder stays, counted
        with serving(found):
            gone = store.import_month(directory(self.addCleanup), JAN, cache, 1, ["DDDUSDT"], log=lambda line: None)
        self.assertEqual(gone["placeholders_unsettled"], 1)

    def test_an_extension_settles_placeholders_and_keeps_what_earlier_imports_settled(self):
        """#5122: a placeholder at the new day's first minute makes the stored minute before it its neighbour, which
        REST settles for every contract, EEEUSDT that trades there too; the extension restates it instead of refusing
        MONTH_EXISTS, and a stored day's settled placeholder stays settled. When the new day's untraded minutes make
        the contracts illiquid (`quiet`), no minute is a placeholder any more: the stored REST rows stay as stored, in
        the extension after it too."""
        earlier, incident = day_ms(JAN) + 12 * 60 * MINUTE, day_ms(date(2025, 1, 2))
        symbols, everyone = ("AAAUSDT", "BTCUSDT", "DDDUSDT"), ["AAAUSDT", "BTCUSDT", "DDDUSDT", "EEEUSDT"]
        settled = lambda at: earlier - MINUTE <= at <= earlier + MINUTE or incident - MINUTE <= at <= incident
        for quiet in (False, True):
            with self.subTest(quiet=quiet):
                found = Exchange(server_time=day_ms(date(2025, 1, 4)))
                for symbol in everyone:
                    found.contract(symbol, onboard=day_ms(date(2024, 12, 1)))
                    found.rest[("LAST", symbol)] = [  # REST's settled minutes hold the trades the archives lack
                        (row[0], row[1], f"{float(row[2]) + 5 * (row[0] >= incident - MINUTE):.2f}", *row[3:5], "4.0",
                         *row[6:]) if settled(row[0])
                        else (*row[:5], "1.5", *row[6:]) for row in minutes(day_ms(JAN), incident + 2 * DAY)]

                def publish(day: date) -> None:  # the day's archives, once it has ended
                    for symbol in everyone:
                        flat = {earlier, incident} if symbol != "EEEUSDT" else set()
                        flat |= {at for at in range(incident, incident + 2 * DAY, 24 * MINUTE)} if quiet and flat else set()
                        held = [(*row[:5], "0" if row[0] in flat else "1.5", *row[6:])
                                for row in minutes(day_ms(day), day_ms(day) + DAY)]
                        found.klines("daily", "LAST", symbol, day.isoformat(), held)
                        found.klines("daily", "MARK", symbol, day.isoformat(),
                                     minutes(day_ms(day), day_ms(day) + DAY, mark=True))
                profile, cache = directory(self.addCleanup), tempdir(self.addCleanup, prefix="market-cache-")
                publish(JAN)
                with serving(found), on(date(2025, 1, 2)):
                    store.import_month(profile, JAN, cache, 1, everyone, log=lambda line: None)
                    klines.import_month(profile, JAN, cache, ["1d"], everyone, log=lambda line: None)
                before = rows(profile, "bar", everyone, day_ms(JAN), incident)
                publish(date(2025, 1, 2))
                once, refused = directory(self.addCleanup), None
                with serving(found), on(date(2025, 1, 3)):
                    try:  # the klines over a restated minute are REST's too
                        store.import_month(profile, JAN, cache, 1, everyone, log=lambda line: None)
                        klines.import_month(profile, JAN, cache, ["1d"], everyone, log=lambda line: None)
                    except Refusal as exc:
                        refused = exc.code
                    store.import_month(once, JAN, cache, 1, everyone, log=lambda line: None)
                    klines.import_month(once, JAN, cache, ["1d"], everyone, log=lambda line: None)
                self.assertEqual(refused, None)
                if quiet:
                    publish(date(2025, 1, 3))
                    with serving(found), on(date(2025, 1, 4)):
                        store.import_month(profile, JAN, cache, 1, everyone, log=lambda line: None)
                    self.assertEqual(rows(profile, "bar", everyone, day_ms(JAN), incident), before)
                    continue
                self.assertEqual(rows(profile, "bar", everyone), rows(once, "bar", everyone))
                self.assertEqual(rows(profile, "kline", everyone), rows(once, "kline", everyone))
                self.assertEqual([row["volume"] for row in rows(profile, "bar", list(symbols), earlier, incident + MINUTE)
                                  .to_pylist() if row["price_type"] == "LAST" and settled(row["ts_open"])], [40_000] * 12)
