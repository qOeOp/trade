"""The market rules that need no market directory: sources against a stand-in exchange, stitching, gaps,
derivation and its check, exact scaling, the universe rule, native names, episode pieces and the
Catalog writers' refusals and the lifecycle manifest's rules."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import json
import shutil
import subprocess
import sys
import unittest
import urllib.parse
from unittest import mock

import numpy as np
import pyarrow as pa

from market import coverage, instrument, lifecycle, read, series, sources, store, universe, writers
from shared import clock
from shared.refusals import refuse
from tests.market.exchange import DAY, MINUTE, Exchange, day_ms, minutes, serving
from tests.helpers import assert_refused, tempdir


T0 = day_ms(date(2025, 3, 1))
REAL_GET = sources._get  # the request function itself, before a test serves the stand-in exchange


def klines(rows):
    """Archive-shaped rows: (open_time, open, high, low, close, volume)."""
    return pa.table([pa.array([row[0] for row in rows], pa.int64()),
                     *(pa.array([row[i] for row in rows], pa.string()) for i in range(1, 6)),
                     pa.array([row[0] + MINUTE - 1 for row in rows], pa.int64())], schema=series.KLINE_SCHEMA)


def bars(rows):
    return {name: np.array([row[i] for row in rows], np.int64) for i, name in enumerate(series.COLUMNS)}


class ExchangeCase(unittest.TestCase):
    """A stand-in exchange holding BTCUSDT serves the sources; archives are cached in a temporary directory."""

    def setUp(self):
        self.cache = tempdir(self.addCleanup, prefix="market-cache-")
        self.exchange = Exchange(server_time=T0)
        self.exchange.contract("BTCUSDT")
        self.enterContext(serving(self.exchange))


class SourceTests(ExchangeCase):
    def setUp(self):
        super().setUp()
        self.exchange.klines("monthly", "LAST", "BTCUSDT", "2025-03", minutes(T0, T0 + 3 * MINUTE))

    def test_the_sources_paper_and_live_read_published_funding_through_load_no_arrow(self):
        # A clean interpreter: this suite imports pyarrow itself.
        loaded = subprocess.run([sys.executable, "-B", "-c", "import market.sources, sys; "
                                 "print(sorted(m for m in sys.modules if m in ('pyarrow', 'numpy')))"],
                                check=True, capture_output=True, text=True).stdout
        self.assertEqual(loaded.strip(), "[]")

    def test_an_archive_is_checked_against_its_checksum_and_cached(self):
        key = f"{sources.UM}/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2025-03.zip"
        path = sources.fetch_archive(self.cache, key)
        self.assertEqual(path.read_bytes(), self.exchange.archives[key])
        asked = len(self.exchange.requests)
        self.assertEqual(sources.fetch_archive(self.cache, key), path)  # verified copy: no request
        self.assertEqual(len(self.exchange.requests), asked)
        path.write_bytes(b"corrupted copy")
        self.assertEqual(sources.fetch_archive(self.cache, key).read_bytes(), self.exchange.archives[key])
        good = self.exchange.archives[key]

        def wrong_checksum(url, path=None):
            if path is None:
                return b"0" * 64 + b"  x\n"
            path.write_bytes(good)
            return b""

        with mock.patch.object(sources, "_get", wrong_checksum):
            shutil.rmtree(self.cache / sources.UM)
            assert_refused(self, "CHECKSUM_MISMATCH", sources.fetch_archive, self.cache, key)
        self.assertFalse((self.cache / key).exists())

    def test_unpublished_and_unreachable_sources_are_coded(self):
        assert_refused(self, "ARCHIVE_NOT_PUBLISHED", sources.fetch_archive, self.cache, f"{sources.UM}/monthly/x.zip")
        found = sources.monthly_archives(self.cache, "klines", "BTCUSDT", "1m", ["2025-02", "2025-03"])
        self.assertEqual(list(found), ["2025-03"])
        assert_refused(self, "SOURCE_SHAPE", sources.monthly_archives, self.cache, "fundingRate", "BTCUSDT", "1m",
                       ["2025-03"])
        assert_refused(self, "SOURCE_SHAPE", sources.monthly_archives, self.cache, "klines", "BTC/USDT", "1m",
                       ["2025-03"])
        assert_refused(self, "SOURCE_SHAPE", sources.monthly_archives, self.cache, "klines", "BTCUSDT", "1m",
                       ["2025-3"])

    def test_an_archive_listed_without_its_checksum_is_not_published(self):
        # XVGUSDT's markPriceKlines of 2025-01-06: the zip answers, its .CHECKSUM 404.
        self.exchange.klines("monthly", "LAST", "BTCUSDT", "2025-02", minutes(T0, T0 + 3 * MINUTE))
        self.exchange.klines("daily", "LAST", "BTCUSDT", "2025-03-01", minutes(T0, T0 + 3 * MINUTE))
        self.exchange.klines("daily", "LAST", "BTCUSDT", "2025-03-02", minutes(T0, T0 + 3 * MINUTE))
        self.exchange.unchecked |= {key for key in self.exchange.archives if "2025-03-02" in key or "2025-02." in key}
        months = ["2024-12", "2025-01", "2025-02", "2025-03"]  # more than three: found by one listing
        self.assertEqual(list(sources.monthly_archives(self.cache, "klines", "BTCUSDT", "1m", months)), ["2025-03"])
        self.assertEqual(list(sources.monthly_archives(self.cache, "klines", "BTCUSDT", "1m", ["2025-02"])), [])
        self.assertEqual(list(sources.daily_archives(self.cache, "klines", "BTCUSDT", ["2025-03-01", "2025-03-02"])),
                         ["2025-03-01"])

    def test_a_listing_entry_without_a_key_refuses(self):
        months = ["2024-12", "2025-01", "2025-02", "2025-03"]  # more than three: found by one listing
        self.assertEqual(list(sources.monthly_archives(self.cache, "klines", "BTCUSDT", "1m", months)), ["2025-03"])
        root = '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{}<IsTruncated>false</IsTruncated>' \
               "</ListBucketResult>"
        for entries in ("<Contents><Key></Key></Contents>", "<Contents><Key/></Contents>",
                        "<CommonPrefixes></CommonPrefixes>", "<CommonPrefixes><Prefix/></CommonPrefixes>"):
            with self.subTest(entries=entries), mock.patch.object(sources, "_get", lambda url, e=entries, **_:
                                                                  root.format(e).encode()):
                assert_refused(self, "SOURCE_SHAPE", sources.monthly_archives, self.cache, "klines", "BTCUSDT", "1m",
                               months)
                assert_refused(self, "SOURCE_SHAPE", sources.archive_symbols)
        truncated = root.replace("false", "true").format("")
        with mock.patch.object(sources, "_get", lambda url, **_: truncated.encode()):
            assert_refused(self, "SOURCE_SHAPE", sources.archive_symbols)

    def test_http_answers_map_to_their_codes(self):
        """Through the real request path: 400 with Binance -1121 is an unknown contract, another 400 a
        malformed request, a lasting 503 unreachable."""
        class Answer:
            def __init__(self, status, body):
                self.status, self.body, self.headers, self.will_close = status, body, {}, False

            def read(self):
                return self.body

        class Connection:
            def __init__(self, answer):
                self.answer = answer

            def request(self, *_, **__):
                pass

            def getresponse(self):
                return self.answer
        cases = (("SOURCE_UNKNOWN_SYMBOL", Answer(400, b'{"code":-1121,"msg":"Invalid symbol."}')),
                 ("SOURCE_UNKNOWN_SYMBOL", Answer(400, b'{"code":-4144,"msg":"Invalid pair."}')),
                 ("SOURCE_SHAPE", Answer(400, b'{"code":-1100,"msg":"Illegal characters found in parameter."}')),
                 ("SOURCE_SHAPE", Answer(400, b"<html>Bad Request</html>")),
                 ("SOURCE_UNREACHABLE", Answer(503, b"busy")))
        for code, answer in cases:
            with self.subTest(code=code), mock.patch.object(sources, "_connection", lambda host, a=answer: Connection(a)), \
                    mock.patch.object(sources.time, "sleep", lambda seconds: None):
                assert_refused(self, code, REAL_GET, f"{sources.REST}/fapi/v1/klines?symbol=X")

    def test_rest_pages_return_closed_rows_and_refuse_unknown_contracts(self):
        rows = minutes(T0, T0 + 4000 * MINUTE)
        self.exchange.rest[("LAST", "BTCUSDT")] = rows
        found = sources.rest_klines("LAST", "BTCUSDT", "1m", T0, T0 + 3500 * MINUTE)
        self.assertEqual([row[0] for row in found], [row[0] for row in rows[:3500]])  # three pages
        self.assertEqual(sources.rest_klines("LAST", "BTCUSDT", "1m", T0, T0 + 10 * MINUTE, now_ms=T0 + 5 * MINUTE)[-1][0],
                         T0 + 4 * MINUTE)  # the minute still open at `now` is not returned
        assert_refused(self, "SOURCE_SHAPE", sources.rest_klines, "LAST", "BTCUSDT", "1m", T0 + 1, T0 + MINUTE)
        assert_refused(self, "SOURCE_SHAPE", sources.rest_klines, "LAST", "BTCUSDT", "3m", T0, T0 + MINUTE)
        assert_refused(self, "SOURCE_UNKNOWN_SYMBOL", sources.rest_klines, "MARK", "GONEUSDT", "1m", T0, T0 + MINUTE)
        self.exchange.funding["BTCUSDT"] = [(T0 + k * 8 * 3_600_000 + 3, "0.0001") for k in range(1500)]
        before = len(self.exchange.requests)
        funding = sources.rest_funding("BTCUSDT", T0, T0 + 1200 * 8 * 3_600_000)
        self.assertEqual((len(funding), funding[0]), (1200, (T0 + 3, "0.0001")))
        self.assertEqual(len(self.exchange.requests) - before, 7)  # six full pages of 200 and the empty end
        before = len(self.exchange.requests)
        short = sources.rest_funding("BTCUSDT", T0, T0 + 3 * 8 * 3_600_000)
        self.assertEqual((len(short), len(self.exchange.requests) - before), (3, 1))
        self.exchange.funding["ETHUSDT"] = [(T0 + k * 8 * 3_600_000 + 3, "0.0002") for k in range(3)]
        before = len(self.exchange.requests)
        swept = sources.rest_funding_all(T0, T0 + 3 * 8 * 3_600_000)
        self.assertEqual((len(swept["BTCUSDT"]), len(swept["ETHUSDT"]), len(self.exchange.requests) - before), (3, 3, 1))
        assert_refused(self, "SOURCE_SHAPE", sources.rest_funding, "BTCUSDT", T0, T0)
        assert_refused(self, "SOURCE_SHAPE", sources.rest_funding_all, T0, T0)

    def test_a_funding_request_waits_by_the_rows_it_asks_for(self):
        """#7029: in 5 minutes Binance allows 500 requests of at most 200 rows and 100 of more; each pace leaves runs half."""
        now, asked = [0.0], []

        def get(url, **_):
            asked.append((int(dict(urllib.parse.parse_qsl(url.split("?")[1]))["limit"]), now[0]))
            return b"[]"
        with mock.patch.object(sources, "_get", get), mock.patch.object(sources, "_NEXT_REST", {}), \
                mock.patch.multiple(sources, FUNDING_INTERVAL=1.25, FUNDING_PAGE_INTERVAL=6.0), \
                mock.patch.object(sources.time, "monotonic", lambda: now[0]), \
                mock.patch.object(sources.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)):
            for _ in range(3):
                sources.rest_funding("BTCUSDT", T0, T0 + MINUTE)
            for _ in range(3):
                sources.rest_funding_all(T0, T0 + MINUTE)
        self.assertEqual(asked, [(200, 0.0), (200, 1.25), (200, 2.5), (1000, 2.5), (1000, 8.5), (1000, 14.5)])

    def test_exchange_info_terms_are_verbatim_and_complete(self):
        observed, listed = sources.rest_exchange_info()
        self.assertEqual(observed, T0 + 3_600_000)
        self.assertEqual({key: listed[0][key] for key in ("symbol", "price_increment", "size_increment",
                                                          "contract_type", "underlying_type", "max_quantity",
                                                          "max_market_quantity")},
                         {"symbol": "BTCUSDT", "price_increment": "0.01", "size_increment": "0.001",
                          "contract_type": "PERPETUAL", "underlying_type": "COIN", "max_quantity": "1000",
                          "max_market_quantity": "120"})
        # A contract without MARKET_LOT_SIZE has no known market orders' cap
        self.exchange.info[0]["filters"] = [entry for entry in self.exchange.info[0]["filters"]
                                            if entry["filterType"] != "MARKET_LOT_SIZE"]
        self.assertIsNone(sources.rest_exchange_info()[1][0]["max_market_quantity"])
        del self.exchange.info[0]["filters"]
        assert_refused(self, "SOURCE_SHAPE", sources.rest_exchange_info)


class StitchTests(ExchangeCase):
    """Monthly, then daily archives, then public REST, one series without a visible seam."""

    def test_monthly_daily_and_rest_fill_each_other_and_report_what_none_holds(self):
        march = minutes(T0, T0 + 3 * DAY)
        held = [row for row in march if not (T0 + DAY <= row[0] < T0 + 2 * DAY)]  # the monthly file lacks day 2
        self.exchange.klines("monthly", "LAST", "BTCUSDT", "2025-03", held)
        self.exchange.klines("daily", "LAST", "BTCUSDT", "2025-03-02",
                             [row for row in march if T0 + DAY <= row[0] < T0 + 2 * DAY - 10 * MINUTE])
        self.exchange.rest[("LAST", "BTCUSDT")] = [row for row in march if row[0] >= T0 + 2 * DAY - 5 * MINUTE]
        table, gaps, used = series.stitch_series(self.cache, "BTCUSDT", "LAST", T0, T0 + 3 * DAY, False, True)
        self.assertEqual(gaps, [(T0 + 2 * DAY - 10 * MINUTE, T0 + 2 * DAY - 5 * MINUTE)])
        self.assertEqual(used, {"monthly": 2 * 1440, "daily": 1430, "rest": 5})
        self.assertEqual(table["open_time"].to_pylist(), sorted(table["open_time"].to_pylist()))
        self.assertEqual(table.column_names, list(sources.COLUMNS))

    def test_a_minute_rest_settles_is_the_one_rest_gives(self):
        # #5091: on 2023-11-10 Binance's monthly archive of BTCUSDT was wrong, on 2023-11-14 its daily one; REST
        # agreed with the right one both times. #5096: on 2025-01-14 both archives held BTCUSDT 13:32 flat with zero
        # volume; REST held trades.
        march = minutes(T0, T0 + 2 * DAY)
        wrong = lambda row: (row[0], *row[1:5], "0.001", *row[6:])  # noqa: E731
        self.exchange.klines("monthly", "LAST", "BTCUSDT", "2025-03",
                             [wrong(row) if T0 + 60 * MINUTE <= row[0] < T0 + 70 * MINUTE else row for row in march])
        self.exchange.klines("daily", "LAST", "BTCUSDT", "2025-03-01",
                             [wrong(row) if T0 + 80 * MINUTE <= row[0] < T0 + 85 * MINUTE else row for row in march[:1440]])
        self.exchange.rest[("LAST", "BTCUSDT")] = march
        table, gaps, used = series.stitch_series(self.cache, "BTCUSDT", "LAST", T0, T0 + 2 * DAY, False, True)
        self.assertEqual((gaps, used), ([], {"monthly": 2 * 1440 - 15, "daily": 0, "rest": 15}))
        self.assertEqual(table["volume"].to_pylist(), [row[5] for row in march])
        self.exchange.rest[("LAST", "BTCUSDT")] = [(*row[:5], "0.002", *row[6:]) if row[0] == T0 + 82 * MINUTE else row
                                                   for row in march]  # neither archive's row
        assert_refused(self, "SOURCE_CONFLICT", series.stitch_series, self.cache, "BTCUSDT", "LAST", T0, T0 + 2 * DAY,
                       False, True)
        placeholder, quiet = [row[0] for row in march if row[5] == "0" and row[0] >= T0 + DAY][:2]
        traded = (placeholder, "100.10", "100.40", "100.00", "100.20", "3.5", placeholder + MINUTE - 1, "0")
        after = placeholder + MINUTE  # the archives hold the minute after a run with part of its trades
        partial = {row[0]: row for row in march}[after]
        self.exchange.rest[("LAST", "BTCUSDT")] = [traded if row[0] == placeholder else
                                                   (*row[:5], "7.0", *row[6:]) if row[0] == after else row
                                                   for row in march]
        table, gaps, used = series.stitch_series(self.cache, "BTCUSDT", "LAST", T0, T0 + 2 * DAY, False, True,
                                                 placeholders=np.array([placeholder]))
        rows = {row["open_time"]: row for row in table.to_pylist()}
        self.assertEqual((rows[placeholder]["high"], rows[placeholder]["volume"]), ("100.40", "3.5"))
        self.assertEqual((rows[after]["high"], rows[after]["volume"]), (partial[2], "7.0"))
        self.assertEqual(rows[quiet]["volume"], "0")  # a minute without trades elsewhere stays the archive's
        self.assertEqual(used["rest"], 15 + 3)  # the disagreements, the placeholder and the minute on each side
        # A run ending at the month's last minute (read from the day before's daily archive) makes its first minute a
        # neighbour.
        self.exchange.klines("daily", "LAST", "BTCUSDT", "2025-02-28",
                             [(T0 - MINUTE, "1.0", "1.0", "1.0", "1.0", "0", T0 - 1, "0")])
        self.assertIn(T0 - MINUTE, series.flat_minutes(self.cache, "BTCUSDT", T0, T0 + 2 * DAY)["flat"])
        self.exchange.rest[("LAST", "BTCUSDT")] = [(*row[:5], "9.0", *row[6:]) if row[0] == T0 else row for row in march]
        table, _, _ = series.stitch_series(self.cache, "BTCUSDT", "LAST", T0, T0 + 2 * DAY, False, True,
                                           placeholders=np.array([T0 - MINUTE]))
        self.assertEqual(table["volume"][0].as_py(), "9.0")
        # A delisted contract REST no longer knows keeps the archive's row.
        self.exchange.klines("monthly", "LAST", "GONEUSDT", "2025-03", march)
        table, _, used = series.stitch_series(self.cache, "GONEUSDT", "LAST", T0, T0 + 2 * DAY, False, False,
                                              placeholders=np.array([placeholder]))
        self.assertEqual((table.num_rows, used["rest"]), (2 * 1440, 0))

    def test_placeholder_minutes_are_flat_in_a_fifth_of_the_liquid_contracts_holding_them(self):
        def held(flat, first=T0, last=T0 + DAY - MINUTE, count=1440):
            return {"first": first, "last": last, "held": count, "flat": np.array(flat, np.int64)}
        incident, lone = T0 + 60 * MINUTE, T0 + 90 * MINUTE
        found = [held([incident]), held([incident, lone]), held([]), held([]), held([]),
                 held([incident], first=T0 + 30 * MINUTE),
                 held([incident, lone]), held([]), held([]), held([]),
                 held(list(range(T0, T0 + 100 * MINUTE, MINUTE)))]  # illiquid: flat in 7% of its minutes
        # incident: 4 of the 10 liquid contracts; lone: 2 of 10, a fifth; a listing after it does not hold it.
        self.assertEqual(series.placeholder_minutes(found).tolist(), [incident, lone])
        # #5131: fewer than MIN_LIQUID liquid contracts are no cross-section, whatever share of them is flat.
        self.assertEqual(series.placeholder_minutes(found[:1] + found[2:9]).tolist(), [])
        self.assertEqual(series.placeholder_minutes(found[:2] + [held([]) for _ in range(9)]).tolist(), [])  # 2 of 11
        self.assertEqual(series.placeholder_minutes([]).tolist(), [])

    def test_a_backfilled_month_asks_every_source_for_its_edges(self):
        march = minutes(T0, T0 + 3 * DAY)
        self.exchange.klines("monthly", "LAST", "BTCUSDT", "2025-03", march[1440:])  # the monthly file lacks day 1
        self.exchange.klines("daily", "LAST", "BTCUSDT", "2025-03-01", march[:1440])
        table, gaps, used = series.stitch_series(self.cache, "BTCUSDT", "LAST", T0, T0 + 3 * DAY, False, True)
        self.assertEqual((table.num_rows, gaps, used["daily"]), (3 * 1440, [], 1440))
        self.exchange.contract("ENDUSDT", status="SETTLING")
        self.exchange.klines("monthly", "LAST", "ENDUSDT", "2025-03", march[:-1440])  # a delisted one lacks the last
        self.exchange.rest[("LAST", "ENDUSDT")] = march[-1440:]
        table, gaps, used = series.stitch_series(self.cache, "ENDUSDT", "LAST", T0, T0 + 3 * DAY, False, False)
        self.assertEqual((table.num_rows, gaps, used["rest"]), (3 * 1440, [], 1440))
        self.exchange.contract("NEWUSDT")
        self.exchange.klines("monthly", "LAST", "NEWUSDT", "2025-03", march[1440:])  # listed on day 2
        table, gaps, _ = series.stitch_series(self.cache, "NEWUSDT", "LAST", T0, T0 + 3 * DAY, False, True)
        self.assertEqual((table["open_time"][0].as_py(), gaps), (T0 + DAY, []))

    def test_a_contract_unknown_to_rest_has_nothing_more_once_it_stopped_trading(self):
        self.exchange.klines("monthly", "LAST", "GONEUSDT", "2025-03", minutes(T0, T0 + 10 * MINUTE))
        table, gaps, _ = series.stitch_series(self.cache, "GONEUSDT", "LAST", T0, T0 + DAY, False, False)
        self.assertEqual((table.num_rows, gaps), (10, []))
        assert_refused(self, "SOURCE_UNKNOWN_SYMBOL", series.stitch_series, self.cache, "GONEUSDT", "LAST", T0,
                       T0 + DAY, True, True)

    def test_conflicting_or_unclosed_minutes_and_unknown_price_types_refuse(self):
        first = klines([(T0, "1.0", "1.0", "1.0", "1.0", "5"), (T0 + MINUTE, "2", "2", "2", "2", "0")])
        tagged = series._tagged(first, 0)
        merged = series._merge([tagged, series._tagged(first.slice(1), 1)], 0, 1 << 62, "X")
        self.assertEqual(merged["open_time"].to_pylist(), [T0, T0 + MINUTE])
        conflict = klines([(T0 + MINUTE, "2", "3", "2", "2", "0")])
        assert_refused(self, "SOURCE_CONFLICT", series._merge, [tagged, series._tagged(conflict, 2)], 0, 1 << 62, "X")
        unclosed = first.set_column(6, "close_time", pa.array([T0 + 5 * MINUTE - 1, T0 + 2 * MINUTE - 1], pa.int64()))
        assert_refused(self, "SOURCE_SHAPE", series._merge, [series._tagged(unclosed, 0)], 0, 1 << 62, "X")
        assert_refused(self, "PRICE_TYPE_UNKNOWN", series.stitch_series, self.cache, "BTCUSDT", "INDEX", T0, T0 + DAY,
                       False, True)


class ShapeTests(ExchangeCase):
    """An archive row outside its own period or off the minute grid refuses before any trimming."""

    def test_microsecond_rows_refuse(self):
        rows = [(r[0] * 1000, *r[1:6], r[6] * 1000 + 999, r[7]) for r in minutes(T0, T0 + 10 * MINUTE)]
        self.exchange.klines("monthly", "LAST", "OLDUSDT", "2025-03", rows)
        assert_refused(self, "SOURCE_SHAPE", series.stitch_series, self.cache, "OLDUSDT", "LAST", T0, T0 + DAY, False,
                       False)

    def test_rows_of_another_period_refuse(self):
        self.exchange.klines("monthly", "LAST", "OLDUSDT", "2025-03", minutes(T0 - 5 * MINUTE, T0 + 5 * MINUTE))
        assert_refused(self, "SOURCE_SHAPE", series.stitch_series, self.cache, "OLDUSDT", "LAST", T0, T0 + DAY, False,
                       False)
        self.exchange.klines("daily", "LAST", "NEWUSDT", "2025-03-02", minutes(T0, T0 + 5 * MINUTE))  # day 1's rows
        assert_refused(self, "SOURCE_SHAPE", series.stitch_series, self.cache, "NEWUSDT", "LAST", T0, T0 + 2 * DAY,
                       False, True)

    def test_duplicates_agree_by_value_at_the_stored_scale(self):
        first = series._tagged(klines([(T0, "1.50", "1.5", "1.5", "1.5", "2.0")]), 0)
        same = series._tagged(klines([(T0, "1.5", "1.50000000", "1.5", "1.5", "2")]), 2)
        self.assertEqual(series._merge([first, same], 0, 1 << 62, "X").num_rows, 1)
        other = series._tagged(klines([(T0, "1.5", "1.5", "1.5", "1.50000001", "2")]), 2)
        assert_refused(self, "SOURCE_CONFLICT", series._merge, [first, other], 0, 1 << 62, "X")


class FundingSlotTests(ExchangeCase):
    """One settlement per hour slot across sources: equal rates are one row, different ones conflict."""

    def setUp(self):
        super().setUp()
        self.feb = day_ms(date(2025, 2, 1))  # February has no archive: REST covers February and March

    def settle(self, rate_rest: str):
        hours = range(self.feb, T0 + DAY, 8 * 3_600_000)
        self.exchange.funding_month("BTCUSDT", "2025-03", [(at + 3, "0.0001") for at in hours if at >= T0])
        self.exchange.funding["BTCUSDT"] = [(at + 5, rate_rest) for at in hours]

    def test_jittered_times_of_one_settlement_are_one_row(self):
        self.settle("0.0001")
        found = store.funding(self.cache, "BTCUSDT", self.feb, T0 + DAY, trading=True)
        self.assertEqual(len(found), 28 * 3 + 3)
        self.assertEqual(found[-3:], [(T0 + 3, "0.0001"), (T0 + 8 * 3_600_000 + 3, "0.0001"),
                                      (T0 + 16 * 3_600_000 + 3, "0.0001")])  # the archive's times are kept

    def test_one_slot_with_two_rates_conflicts(self):
        self.settle("0.0002")
        assert_refused(self, "SOURCE_CONFLICT", store.funding, self.cache, "BTCUSDT", self.feb, T0 + DAY, trading=True)
        self.exchange.funding_month("ETHUSDT", "2025-03", [(T0 + 3, "0.0001"), (T0 + 600_000, "0.0001")])
        assert_refused(self, "SOURCE_SHAPE", store.funding, self.cache, "ETHUSDT", T0, T0 + DAY, trading=True)


class FundingSpacingTests(unittest.TestCase):
    def test_a_lone_multiple_of_the_spacing_is_missing_settlements_and_a_new_spacing_is_a_change(self):
        hour = 3_600_000
        four = [T0 + index * 4 * hour + 3 for index in range(8)]
        self.assertEqual(coverage.funding_spacing(four[:3] + four[5:]),  # two settlements missing
                         {"spacing": [{"spacing_ms": 4 * hour, "from_ms": four[0], "to_ms": four[-1]}],
                          "missing_settlements": [{"after_ms": four[2], "before_ms": four[5], "missing": 2}]})
        changed = [T0 + index * 8 * hour for index in range(4)] + [T0 + 24 * hour + index * 4 * hour for index in (1, 2)]
        self.assertEqual(coverage.funding_spacing(changed)["spacing"],
                         [{"spacing_ms": 8 * hour, "from_ms": T0, "to_ms": T0 + 24 * hour},
                          {"spacing_ms": 4 * hour, "from_ms": T0 + 24 * hour, "to_ms": T0 + 32 * hour}])
        self.assertEqual(coverage.funding_spacing(changed)["missing_settlements"], [])
        self.assertEqual(coverage.funding_spacing([T0]), {"spacing": [], "missing_settlements": []})


class GapTests(unittest.TestCase):
    def test_missing_intervals_are_half_open_and_zero_volume_is_not_a_gap(self):
        times = np.array([T0, T0 + MINUTE, T0 + 4 * MINUTE])
        facts = series.missing_intervals(times, T0, T0 + 6 * MINUTE, MINUTE, np.array([0, 3, 0]))
        self.assertEqual(facts, {"intervals": [(T0 + 2 * MINUTE, T0 + 4 * MINUTE), (T0 + 5 * MINUTE, T0 + 6 * MINUTE)],
                                 "missing_count": 3, "present_count": 3, "first_ms": T0, "last_ms": T0 + 4 * MINUTE,
                                 "zero_volume_count": 2})
        self.assertEqual(series.missing_intervals(times, T0, T0, MINUTE)["intervals"], [])
        assert_refused(self, "GRID_MISALIGNED", series.missing_intervals, np.array([T0, T0 + 1]), T0, T0 + DAY, MINUTE)
        assert_refused(self, "GRID_MISALIGNED", series.missing_intervals, times, T0, T0 + DAY, MINUTE, np.array([1]))


class DerivationTests(unittest.TestCase):
    def test_open_high_low_skip_untraded_minutes(self):
        derived = series.derive_bars(bars([(T0, 1878, 1878, 1878, 1878, 0), (T0 + MINUTE, 1877, 1880, 1876, 1879, 10),
                                           (T0 + 2 * MINUTE, 1879, 1879, 1879, 1879, 0),
                                           (T0 + 3 * MINUTE, 1879, 1881, 1878, 1880, 4),
                                           (T0 + 4 * MINUTE, 1880, 1890, 1870, 1885, 0)]))
        self.assertEqual({name: derived[name].tolist() for name in series.COLUMNS},
                         {"ts_open": [T0], "open": [1877], "high": [1881], "low": [1876], "close": [1885],
                          "volume": [14]})

    def test_untraded_days_use_every_minute_and_a_day_starts_at_utc_midnight(self):
        derived = series.derive_bars(bars([(T0, 5, 6, 4, 5, 0), (T0 + MINUTE, 5, 7, 3, 6, 0)]))
        self.assertEqual([derived[name][0] for name in ("open", "high", "low", "close")], [5, 7, 3, 6])
        days = series.derive_bars(bars([(T0 - MINUTE, 1, 1, 1, 1, 1), (T0, 2, 2, 2, 2, 1), (T0 + 3 * DAY, 3, 3, 3, 3, 1)]))
        self.assertEqual((days["ts_open"].tolist(), days["close"].tolist()), ([T0 - DAY, T0, T0 + 3 * DAY], [1, 2, 3]))

    def test_derivation_refuses_unsorted_input_and_overflow(self):
        assert_refused(self, "GRID_MISALIGNED", series.derive_bars,
                       bars([(T0 + MINUTE, 1, 1, 1, 1, 1), (T0, 1, 1, 1, 1, 1)]))
        big = np.iinfo(np.int64).max // 2 + 1
        assert_refused(self, "VOLUME_OVERFLOW", series.derive_bars,
                       bars([(T0, 1, 1, 1, 1, big), (T0 + MINUTE, 1, 1, 1, 1, big)]))


class ScalingTests(unittest.TestCase):
    def test_exact_scaling_and_float_tails(self):
        values, rounded = store.scaled(pa.array(["0.1878", "126208.5", "0"]), 8, "p")
        self.assertEqual((values.tolist(), rounded), ([18_780_000, 12_620_850_000_000, 0], 0))
        values, rounded = store.scaled(pa.array(["108824285.69999999", "12.5"]), 4, "v", float_tails=True)
        self.assertEqual((values.tolist(), rounded), ([1_088_242_857_000, 125_000], 1))
        assert_refused(self, "SCALE_LOSS", store.scaled, pa.array(["0.123456789"]), 8, "p")
        assert_refused(self, "SCALE_LOSS", store.scaled, pa.array(["12.34567"]), 4, "v", float_tails=True)
        values, rounded = store.scaled(pa.array([repr(0.1 + 0.2)]), 4, "v", float_tails=True)
        self.assertEqual((values.tolist(), rounded), ([3_000], 1), "float arithmetic residue is a float tail")
        # a real fifth decimal of a large volume is not a float tail
        assert_refused(self, "SCALE_LOSS", store.scaled, pa.array(["20000000.00001"]), 4, "v", float_tails=True)
        assert_refused(self, "SCALE_RANGE", store.scaled, pa.array(["1000000000000000"]), 8, "v")

    def test_inconsistent_bars_and_mark_volumes_refuse(self):
        assert_refused(self, "SOURCE_SHAPE", store.bar_rows, klines([(T0, "2", "1.5", "1", "1.5", "0")]), "X", "LAST")
        assert_refused(self, "SOURCE_SHAPE", store.bar_rows, klines([(T0, "1", "1", "1", "1", "3")]), "X", "MARK")
        self.assertEqual(store.bar_rows(klines([(T0, "1", "1", "1", "1", "0")]), "X", "MARK")[0]["volume"].tolist(), [0])


class UniverseTests(unittest.TestCase):
    def test_classification_reasons(self):
        def item(symbol, contract_type="PERPETUAL", underlying="COIN", base=None):
            return {"symbol": symbol, "contract_type": contract_type, "underlying_type": underlying,
                    "base_asset": base or symbol.removesuffix("USDT")}
        cases = {"BTCUSDT": (item("BTCUSDT"), None), "BTCDOMUSDT": (item("BTCDOMUSDT", underlying="INDEX"), "index"),
                 "XAUUSDT": (item("XAUUSDT", "TRADIFI_PERPETUAL", "COMMODITY"), "contract_type:TRADIFI_PERPETUAL"),
                 "OPENAIUSDT": (item("OPENAIUSDT", underlying="PREMARKET"), "underlying:PREMARKET"),
                 "USDCUSDT": (item("USDCUSDT"), "stablecoin"), "FOOTBALLUSDT": (None, "index"),
                 "DOTECOUSDT": (None, "index"),
                 "FDUSDUSDT": (None, "stablecoin"), "EOSUSDT": (None, None),
                 "BTCUSDT_250328": (None, "not_usdt_perpetual"), "ETHBTC": (None, "not_usdt_perpetual")}
        for symbol, (given, reason) in cases.items():
            with self.subTest(symbol=symbol):
                found = universe.classify_contract(symbol, given)
                self.assertEqual((found["eligible"], found["reason"]), (reason is None, reason))
        assert_refused(self, "EXCHANGE_INFO_MALFORMED", universe.classify_contract, "BTCUSDT", item("ETHUSDT"))
        assert_refused(self, "EXCHANGE_INFO_MALFORMED", universe.classify_contract, "BTCUSDT", {"symbol": "BTCUSDT"})

    @staticmethod
    def days(first: date, last: date) -> set[date]:
        return {first + timedelta(days=i) for i in range((last - first).days + 1)}

    def test_a_member_traded_the_eve_after_thirty_unbroken_days_and_stays_after_delisting(self):
        trading = {"OLDUSDT": self.days(date(2021, 1, 1), date(2021, 6, 3)),
                   "NEWUSDT": self.days(date(2021, 4, 5), date(2021, 6, 3)),       # 26 days before May
                   "GONEUSDT": self.days(date(2021, 1, 1), date(2021, 5, 10)),     # delisted in May
                   "RELISTUSDT": self.days(date(2020, 6, 1), date(2021, 1, 31)) | self.days(date(2021, 4, 10),
                                                                                           date(2021, 6, 3)),
                   "STABLEUSDT": self.days(date(2021, 1, 1), date(2021, 6, 3))}
        classes = [universe.classify_contract(symbol, None) for symbol in trading]
        classes[-1] = {"symbol": "STABLEUSDT", "eligible": False, "reason": "stablecoin"}
        self.assertEqual(universe.monthly_universe(classes, trading, date(2021, 5, 1)), ["GONEUSDT", "OLDUSDT"])
        self.assertEqual(universe.monthly_universe(classes, trading, date(2021, 6, 1)),
                         ["NEWUSDT", "OLDUSDT", "RELISTUSDT"])
        assert_refused(self, "MONTH_NOT_FIRST_DAY", universe.monthly_universe, classes, trading, date(2021, 5, 2))

    def test_a_running_runs_month_is_the_rules_from_daily_klines_and_certain_before_it_is_given(self):
        first, eve = date(2026, 12, 2), date(2026, 12, 31)

        def rows(*, untraded=(), until=eve, begins=first):
            return [(clock.day_ms(begins + timedelta(days=n)), "1", "1", "1", "1",
                     "0.000" if begins + timedelta(days=n) in untraded else "3") for n in range((until - begins).days + 1)]
        answers = {"OLDUSDT": rows(), "NEWUSDT": rows(begins=date(2026, 12, 3)), "GAPUSDT": rows(untraded=(date(2026, 12, 9),)),
                   "STOPPEDUSDT": rows(until=date(2026, 12, 20)), "GONEUSDT": refuse("SOURCE_UNKNOWN_SYMBOL", "gone")}

        def klines(price_type, symbol, interval, low, high, now_ms, patient):
            self.assertEqual((price_type, interval, low, high, now_ms, patient),
                             ("LAST", "1d", clock.day_ms(first), clock.day_ms(date(2027, 1, 1)), clock.day_ms(date(2027, 1, 1)) + 1, False))
            if isinstance(answers[symbol], Exception):
                raise answers[symbol]
            return answers[symbol]
        during, after = clock.day_ns(eve) + 12 * 3600 * 10**9, clock.day_ns(date(2027, 1, 1))
        with mock.patch.object(sources, "rest_klines", klines):
            for now in (during, after):
                self.assertEqual(json.loads(universe.month_file(list(answers), "2027-01", now)),
                                 {"market_day": "2026-12-31", "members": ["OLDUSDT"]})
            answers["QUIETUSDT"] = rows(untraded=(eve,))  # it may still trade today
            self.assertIsNone(universe.month_file(list(answers), "2027-01", during))
            self.assertEqual(json.loads(universe.month_file(list(answers), "2027-01", after))["members"], ["OLDUSDT"])
            answers["OLDUSDT"] = refuse("SOURCE_UNREACHABLE", "no answer")  # never taken for a delisting
            assert_refused(self, "SOURCE_UNREACHABLE", universe.month_file, list(answers), "2027-01", after)

    def test_member_months_merge_into_intervals(self):
        paths = universe.merge_months([(date(2025, 12, 1), "A"), (date(2026, 1, 1), "A"), (date(2026, 3, 1), "A"),
                                       (date(2025, 12, 1), "B")])
        ns = clock.day_ns
        self.assertEqual(paths["A"], [[ns(date(2025, 12, 1)), ns(date(2026, 2, 1))],
                                      [ns(date(2026, 3, 1)), ns(date(2026, 4, 1))]])
        self.assertEqual(paths["B"], [[ns(date(2025, 12, 1)), ns(date(2026, 1, 1))]])
        self.assertEqual(ns(date(1970, 2, 1)), 31 * 86_400 * 10**9)


class NativeTests(unittest.TestCase):
    def test_native_names_number_episodes_and_keep_non_ascii_coins(self):
        self.assertEqual(lifecycle.native_symbol("BTCUSDT"), "BTCUSDT-PERP.BINANCE")
        self.assertEqual(lifecycle.native_symbol("1000PEPEUSDT", 2), "1000PEPEUSDT-E2-PERP.BINANCE")
        self.assertEqual(lifecycle.native_symbol("币安人生USDT"), "币安人生USDT-PERP.BINANCE")
        for name in ("BTC-USDT", "BTC/USDT", "BTC_USDT"):
            assert_refused(self, "SYMBOL_SHAPE", lifecycle.native_symbol, name)
        assert_refused(self, "SYMBOL_SHAPE", lifecycle.native_symbol, "ETHBTC")
        assert_refused(self, "EPISODE_INDEX", lifecycle.native_symbol, "BTCUSDT", 0)

    def test_episodes_split_a_reused_ticker_and_drop_half_minutes(self):
        def status(iid, action, at):
            return {"type": "InstrumentStatus", "instrument_id": iid, "action": action, "ts_event": at, "ts_init": at}
        first, second = "AIAUSDT-E1-PERP.BINANCE", "AIAUSDT-E2-PERP.BINANCE"
        ended = (T0 + 10 * MINUTE + 30_000) * 1_000_000  # mid-minute
        episodes = [{"instrument_id": first, "start_ns": T0 * 1_000_000, "events": [status(first, "CLOSE", ended)]},
                    {"instrument_id": second, "start_ns": (T0 + 20 * MINUTE) * 1_000_000, "events": []}]
        raw = {"last": bars([(T0 + i * MINUTE, 1, 1, 1, 1, 1) for i in range(30)]),
               "mark": bars([(T0 + i * MINUTE, 1, 1, 1, 1, 0) for i in range(30)]),
               "funding": [(T0 + 5 * MINUTE, Decimal("0.0001")),
                                                     (T0 + 25 * MINUTE, Decimal("0.0002"))]}
        pieces = lifecycle.split_episodes("AIAUSDT", episodes, raw, T0 * 1_000_000, (T0 + DAY) * 1_000_000)
        self.assertEqual([(piece["index"], piece["catalog_dir"], len(piece["last"]["ts_open"]), len(piece["funding"]))
                          for piece in pieces], [(1, "episode-1", 10, 1), (2, "episode-2", 10, 1)])
        single = lifecycle.split_episodes("AIAUSDT", None, raw, 0, 1)
        self.assertEqual((single[0]["catalog_dir"], single[0]["instrument_id"]), ("", "AIAUSDT-PERP.BINANCE"))
        assert_refused(self, "EPISODE_SHAPE", lifecycle.split_episodes, "AIAUSDT",
                       [{**episodes[0], "instrument_id": second}], raw, 0, 1)


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="market-writers-")

    def test_writers_refuse_unsorted_or_inexact_data(self):
        from nautilus_trader.model import InstrumentId
        from nautilus_trader.persistence import ParquetDataCatalog
        catalog = ParquetDataCatalog(str(self.root))
        iid = InstrumentId.from_str("BTCUSDT-PERP.BINANCE")
        backwards = bars([(T0 + MINUTE, 100, 100, 100, 100, 1), (T0, 100, 100, 100, 100, 1)])
        fine = bars([(T0, 1_000_000_000, 1_000_000_000, 1_000_000_000, 1_000_000_000, 10_000)])
        bar_type = f"{iid}-1-MINUTE-LAST-EXTERNAL"
        assert_refused(self, "SERIES_UNSORTED", writers.write_bars, catalog, bar_type, backwards, MINUTE, 2, 3)
        assert_refused(self, "EXPORT_INEXACT", writers.write_bars, catalog, bar_type,
                       bars([(T0, 123_456_789, 123_456_789, 123_456_789, 123_456_789, 1)]), MINUTE, 2, 3)
        self.assertEqual(writers.write_bars(catalog, bar_type, fine, MINUTE, 2, 3), 1)
        # a volume finer than the size step is written at the instrument's size precision, which Nautilus's matching
        # engine requires of every bar (#5613); half up
        finer = f"{iid}-5-MINUTE-LAST-EXTERNAL"
        writers.write_bars(catalog, finer, bars([(T0, *[1_000_000_000] * 4, 12_345), (T0 + MINUTE, *[1_000_000_000] * 4, 15_000)]),
                          MINUTE, 2, 0)
        self.assertEqual([(str(bar.volume), bar.volume.precision) for bar in catalog.query_bars([finer])], [("1", 0), ("2", 0)])
        assert_refused(self, "SERIES_UNSORTED", writers.write_marks, catalog, iid, backwards, MINUTE, 8)
        assert_refused(self, "EXPORT_INEXACT", writers.write_marks, catalog, iid, bars([(T0, 1, 1, 1, 123_456_789, 0)]),
                       MINUTE, 2)
        assert_refused(self, "SERIES_UNSORTED", writers.write_funding, self.root, str(iid),
                       [(T0, Decimal("0.0001")), (T0, Decimal("0.0001"))])
        assert_refused(self, "SERIES_UNSORTED", writers.write_metrics, self.root, str(iid),
                       [(T0, Decimal("1"), None, None, None)] * 2, [])
        assert_refused(self, "FUNDING_RATE_SHAPE", writers.write_funding, self.root, str(iid), [(T0, "x")])
        assert_refused(self, "FUNDING_RATE_SHAPE", writers.write_funding, self.root, str(iid), [(T0, Decimal("NaN"))])
        self.assertEqual(writers.write_funding(self.root, str(iid), []), 0)

    def test_a_catalog_file_ends_where_the_time_changes_and_a_trade_file_at_the_month_too(self):
        end = day_ms(date(2025, 2, 1))
        cases = (([[1, 2, 3, 4], [5]], False, [[1, 2, 3], [4, 5]]), ([[1], [2, 3]], False, [[1, 2, 3]]),
                 ([[1, 2, 2, 2], [3]], False, [[1], [2, 2, 2], [3]]),
                 ([[1, 1, 1], [1, 1, 2]], False, [[1, 1, 1, 1, 1], [2]]),  # a burst longer than a chunk is one file
                 ([[end - 1], [end, end]], True, [[end - 1], [end, end]]), ([[end - 1], [end, end]], False, [[end - 1, end, end]]),
                 ([[]], True, []))
        with mock.patch.object(writers, "CHUNK", 3):
            for batches, monthly, files_ in cases:
                with self.subTest(batches=batches, monthly=monthly):
                    checked: list = []
                    parts = list(writers._parts([[(ts,) for ts in batch] for batch in batches], 1, checked.append,
                                                AssertionError, monthly))
                    self.assertEqual([part[:, 0].tolist() for part in parts], files_)
                    self.assertEqual([block[:, 0].tolist() for block in checked], [batch for batch in batches if batch])
            for batches in ([[2, 1]], [[2], [1]]):
                with self.assertRaises(ZeroDivisionError):
                    list(writers._parts([[(ts,) for ts in batch] for batch in batches], 1, list, ZeroDivisionError))

    def test_instruments_take_terms_widen_precision_only_and_settle_in_usdt(self):
        terms = {"symbol": "BTCUSDT", "observed_at": 1, "terms_source": "exchange_info", "price_increment": "0.10",
                 "size_increment": "0.001", "min_quantity": "0.001", "max_quantity": "1000", "min_notional": "50",
                 "min_price": "556.80", "max_price": "4529764"}
        def build(precision, on_grid=True, symbol="BTCUSDT", **changed):
            made, record = instrument.build_instrument(symbol, {**terms, **changed}, precision,
                                                       f"{symbol}-PERP.BINANCE", on_grid=on_grid)
            return str(made.price_increment), made.price_precision, record["price_precision_widened"]
        # On the tick's grid the tick is written at the precision the history needs, never widened
        self.assertEqual(build(3), ("0.100", 3, False))
        self.assertEqual(build(2), ("0.10", 2, False))
        self.assertEqual(build(2, price_increment="0.1"), ("0.10", 2, False))
        # 2021 BTCUSDT prices sit on the 0.01 grid: same decimals as the current 0.10, a different grid
        self.assertEqual(build(2, on_grid=False), ("0.01", 2, True))
        self.assertEqual(build(2, on_grid=False, price_increment="0.01"), ("0.01", 2, False))
        assert_refused(self, "PRECISION_NARROWED", build, 0)
        # Binance writes a tick at the display precision: 0.0001000 is 0.0001, whose four decimals bound the precision
        self.assertEqual(build(7, price_increment="0.0001000"), ("0.0001000", 7, False))
        self.assertEqual(build(4, on_grid=False, price_increment="0.0001000"), ("0.0001", 4, False))
        assert_refused(self, "PRECISION_NARROWED", build, 3, price_increment="0.0001000")
        assert_refused(self, "TERMS_INVALID", build, 2, price_increment="0")
        assert_refused(self, "TERMS_INVALID", build, 2, min_price="9999999")
        assert_refused(self, "UNSUPPORTED_QUOTE", build, 2, symbol="BTCUSDC")
        # The market orders' cap rides in the instrument's info, which the replay's margins keep (engine.with_margins)
        from engine.run import with_margins
        made, _ = instrument.build_instrument("BTCUSDT", {**terms, "max_market_quantity": "120"}, 2,
                                              "BTCUSDT-PERP.BINANCE", on_grid=True)
        self.assertEqual((made.info, with_margins(made, ("0.2", "0.1")).info), ({"max_market_quantity": "120"},) * 2)
        made, _ = instrument.build_instrument("BTCUSDT", terms, 2, "BTCUSDT-PERP.BINANCE", on_grid=True)
        self.assertEqual(made.info, {})
        # The exchange's order limits reach the instrument Nautilus checks every order against
        self.assertEqual(tuple(map(str, (made.min_quantity, made.max_quantity, made.min_price, made.max_price,
                                         made.min_notional))), ("0.001", "1000", "556.80", "4529764", "50.00000000 USDT"))
        assert_refused(self, "TERMS_INVALID", build, 2, max_market_quantity="0")
        assert_refused(self, "TERMS_INVALID", build, 2, max_market_quantity="0.0001")

    def test_a_tick_written_with_trailing_zeros_widens_to_the_prices_decimals_off_its_grid(self):
        # 币安人生USDT: exchangeInfo ticks '0.0001000' since 2026-06-10; its history before trades on 0.00001
        terms = {"symbol": "XUSDT", "observed_at": 1, "terms_source": "exchange_info", "price_increment": "0.0001000",
                 "size_increment": "1", "min_quantity": "1", "max_quantity": "1000", "min_notional": "5",
                 "min_price": "0.0001000", "max_price": "200"}
        history = np.array([17_573_000, 17_612_000, 17_539_000, 17_591_000])  # 0.17573 ... at scale 8
        places, grid = writers.needed_decimals(history, 8), writers.on_grid(history, terms["price_increment"], 8)
        self.assertEqual((places, grid), (5, False))
        precision = writers.price_precision(terms["price_increment"], places, grid)
        made, record = instrument.build_instrument("XUSDT", terms, precision, "XUSDT-PERP.BINANCE", on_grid=grid)
        self.assertEqual((str(made.price_increment), made.price_precision, record["price_precision_widened"]),
                         ("0.00001", 5, True))
        on_tick = np.array([17_570_000, 17_610_000])
        self.assertEqual(writers.price_precision(terms["price_increment"], writers.needed_decimals(on_tick, 8),
                                                writers.on_grid(on_tick, terms["price_increment"], 8)), 7)

    def test_prices_off_the_terms_grid_get_a_step_a_market_order_fills_on(self):
        from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
        from nautilus_trader.common import LoggerConfig, LogLevel
        from nautilus_trader.execution import MakerTakerFeeModel
        from nautilus_trader.model import BarType, MarkPriceUpdate, OrderSide, Quantity, StrategyId, TraderId
        from nautilus_trader.persistence import ParquetDataCatalog
        from nautilus_trader.trading import Strategy, StrategyConfig
        from engine.run import ACCOUNT_CONTRACT, add_venue
        self.assertTrue(writers.on_grid(np.array([2_931_560_000_000, 0]), "0.10", 8))
        self.assertTrue(writers.on_grid(np.array([], np.int64), "0.10", 8))
        self.assertFalse(writers.on_grid(np.array([2_931_560_000_000, 2_931_566_000_000]), "0.10", 8))
        self.assertFalse(writers.on_grid(np.array([1]), "0.000000005", 8))  # finer than the stored quantum
        terms = {"symbol": "BTCUSDT", "observed_at": 1, "terms_source": "exchange_info", "price_increment": "0.10",
                 "size_increment": "0.001", "min_quantity": "0.001", "max_quantity": "1000", "min_notional": "50",
                 "min_price": "556.80", "max_price": "4529764"}
        minute = bars([(T0 + i * MINUTE, 2_931_566_000_000, 2_931_789_000_000, 2_931_123_000_000,
                        2_931_401_000_000, 10_000) for i in range(3)])
        prices = [minute[name] for name in ("open", "high", "low", "close")]
        precision = max(writers.needed_decimals(values, 8) for values in prices)
        made, _ = instrument.build_instrument("BTCUSDT", terms, precision, "BTCUSDT-PERP.BINANCE",
                                              on_grid=all(writers.on_grid(values, "0.10", 8) for values in prices))
        catalog = ParquetDataCatalog(str(self.root))
        bar_type = f"{made.id}-1-MINUTE-LAST-EXTERNAL"
        writers.write_bars(catalog, bar_type, minute, MINUTE, precision, 3)

        class Buy(Strategy):
            def on_start(self):
                self.subscribe_bars(BarType.from_str(bar_type))

            def on_bar(self, bar):
                if not self.cache.orders():
                    self.submit_order(self.order_factory.market(made.id, OrderSide.BUY, Quantity.from_str("0.010")))

        engine = BacktestEngine(BacktestEngineConfig(trader_id=TraderId(ACCOUNT_CONTRACT["trader_id"]),
                                                     logging=LoggerConfig(stdout_level=LogLevel.ERROR)))
        try:
            add_venue(engine, MakerTakerFeeModel(Decimal("0.0002"), Decimal("0.0005")))
            engine.add_instrument(made)
            engine.add_strategy(Buy(StrategyConfig(strategy_id=StrategyId("P-1"))))
            loaded = catalog.query_bars([bar_type])
            engine.add_data([event for bar in loaded
                             for event in (MarkPriceUpdate(made.id, bar.close, bar.ts_event, bar.ts_init), bar)])
            engine.run()
            self.assertEqual(len(engine.generate_fills_report()), 1)
        finally:
            engine.dispose()


class ReturnTests(unittest.TestCase):
    def test_the_basket_weighs_the_month_members_that_have_a_return(self):
        closes = {"BTCUSDT": {"2026-01-31": 100, "2026-02-01": 110, "2026-02-02": 99},
                  "AAA": {"2026-01-31": 10, "2026-02-01": 11},
                  "BBB": {"2026-01-31": 20, "2026-02-01": 18, "2026-02-02": 27}}
        found = read.returns_from(closes, {"2026-02": {"AAA", "BBB"}}, ["2026-02-01", "2026-02-02"])
        self.assertAlmostEqual(found["btc"][0], 0.1)
        self.assertAlmostEqual(found["btc"][1], -0.1)
        self.assertAlmostEqual(found["basket"][0], (0.1 - 0.1) / 2)
        self.assertAlmostEqual(found["basket"][1], 0.5, msg="AAA stopped trading: it drops out after its last return")


class LifecycleTests(unittest.TestCase):
    """What lifecycle.validate_lifecycle refuses of a manifest's sources, instrument IDs and event clocks."""
    DAY, AAA, BBB = "2025-03-01", "AAAUSDT-E1-PERP.BINANCE", "BBBUSDT-E1-PERP.BINANCE"
    FILES = {"notice.txt": b"the exchange notice", "../notice.txt": b"the exchange notice"}

    def status(self, action: str, at: int, instrument_id: str | None = None) -> dict:
        return {"type": "InstrumentStatus", "instrument_id": instrument_id or self.AAA, "action": action, "ts_event": at,
                "ts_init": at, "reason": "delisting", "trading_event": None, "is_trading": None, "is_quoting": None,
                "is_short_sell_restricted": None}

    def episode(self, symbol: str = "AAAUSDT", instrument_id: str | None = None, sources=("notice.txt",), events=()) -> dict:
        return {"symbol": symbol, "instrument_id": instrument_id or self.AAA, "start_ns": 0, "sources": list(sources),
                "events": list(events)}

    def validate(self, *episodes: dict) -> dict:
        manifest = {"format": lifecycle.FORMAT, "market_day": self.DAY, "episodes": list(episodes)}
        return lifecycle.validate_lifecycle(manifest, self.DAY, self.FILES)

    def test_a_manifest_that_keeps_every_rule_is_taken(self):
        ended = self.episode(events=[self.status("PRE_CLOSE", 5), self.status("CLOSE", 10)])
        other = self.episode("BBBUSDT", self.BBB)
        self.assertEqual(self.validate(ended, other), {"AAAUSDT": [ended], "BBBUSDT": [other]})

    def test_each_broken_rule_is_refused(self):
        status, episode = self.status, self.episode
        for name, episodes in (
                ("a held source above the bundle", [episode(sources=["../notice.txt"])]),
                ("a terminated instrument ID again", [episode(events=[status("CLOSE", 10)]), episode("BBBUSDT", self.AAA)]),
                ("an active instrument ID of two symbols", [episode(), episode("BBBUSDT", self.AAA)]),
                ("a decreasing clock", [episode(events=[status("PRE_CLOSE", 10), status("PRE_CLOSE", 5)])]),
                ("an event after the termination", [episode(events=[status("CLOSE", 5), status("PRE_CLOSE", 10)])])):
            with self.subTest(name):
                assert_refused(self, "LIFECYCLE_INPUT", self.validate, *episodes)
