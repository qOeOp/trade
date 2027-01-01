"""If this fails, a preliminary comparison writes into the market directory, fetches minutes the market already
holds, misses those it lacks, or waits out Binance's rate limits instead of stopping (crosscheck.preliminary,
market.sources)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import hashlib
import heapq
import itertools
import json
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock
import urllib.parse

import numpy as np
import pyarrow.parquet as pq

from engine.config import METRICS_RHYTHMS, MINUTE_NS
from engine.metrics import PUBLISHED_NS
from market import export, files, index_klines, kline_flow, klines, read, series, sources, universe
from paper import comparisons
from registration import seams as registration_seams
from crosscheck import fed, preliminary, rerun
from shared import clock
from shared.errors import Refusal
from tests.helpers import assert_refused, refused
from tests.market import directory

DAY_MS = int(np.datetime64("2026-11-01T00:00:00", "ms").astype(np.int64))
MINUTE = 60_000
DAY = 24 * 60 * MINUTE
SCALE = 10**8


def stored(minutes: int, volume: int = 5) -> dict:
    opens = np.arange(minutes, dtype=np.int64) * MINUTE + DAY_MS
    price = np.full(minutes, 100 * SCALE, np.int64)
    return {"ts_open": opens, "open": price, "high": price, "low": price, "close": price,
            "volume": np.full(minutes, volume * SCALE, np.int64)}


def rest_rows(price_type, symbol, interval, start_ms, end_ms, now_ms=None, patient=True):
    assert patient is False
    return [(at, "101.0", "101.0", "101.0", "101.0", "0" if price_type == "MARK" else "2", at + MINUTE - 1, "0")
            for at in range(start_ms, end_ms, MINUTE)]


def digests(root: Path) -> dict[str, str]:
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file()}


class Overlay(unittest.TestCase):
    def setUp(self):
        hourly = mock.patch.object(preliminary, "_hourly_reads_left", return_value=0)  # whatever the minute the test runs at
        hourly.start()
        self.addCleanup(hourly.stop)
        self.market = {"name": "market", "holds": "market", **directory.directory(self.addCleanup)}
        directory.seed(self.market, month="2026-11", through="2026-11-02",
                       terms=[("BTCUSDT", {"price_increment": "0.1", "size_increment": "0.001"})],
                       bars={("BTCUSDT", kind): stored(10, 5 if kind == "LAST" else 0) for kind in ("LAST", "MARK")},
                       funding={"BTCUSDT": [(DAY_MS, Decimal("0.0001"))]},
                       members=[(date(2026, 11, 1), "BTCUSDT"), (date(2026, 12, 1), "BTCUSDT")])
        self.before = digests(Path(self.market["root"]))

    def test_rest_adds_only_what_the_market_lacks_and_the_market_is_left_as_it_was(self):
        asked = []

        def klines(*args, **kwargs):
            asked.append(args[0:1] + args[3:5])
            return rest_rows(*args, **kwargs)
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(sources, "rest_klines", klines), \
                mock.patch.object(sources, "rest_funding", return_value=[(DAY_MS + 8 * 60 * MINUTE + 3, "0.0002")]), \
                mock.patch.object(sources, "rest_funding_all", side_effect=AssertionError("swept 1 symbol")):
            root = Path(temporary) / "market"
            profile, fetched = preliminary.overlay(self.market, ["BTCUSDT"], (DAY_MS + 5 * MINUTE) * 10**6,
                                                   (DAY_MS + 9 * 60 * MINUTE) * 10**6, [], root)
            self.assertEqual(asked, [("LAST", DAY_MS + 10 * MINUTE, DAY_MS + 540 * MINUTE),
                                     ("MARK", DAY_MS + 10 * MINUTE, DAY_MS + 540 * MINUTE)])
            self.assertEqual(fetched["fetched"]["BTCUSDT"]["LAST"]["bars"], 530)
            self.assertEqual((fetched["data_source"], profile["root"], profile["name"]), ("rest", str(root), "market-rest"))
            bars = read.stored_bars(profile, None, "BTCUSDT", "LAST", "1m", "2026-11-01T00:05:00Z",
                                    "2026-11-01T09:00:00Z", None)
            self.assertEqual(bars["bars"]["count"], 535)
            self.assertEqual([row[1] for row in bars["funding"]["rows"]], ["0.0002"])
            self.assertTrue((root / "instrument.parquet").is_symlink())
            self.assertFalse((root / "bar" / "2026-11.parquet").is_symlink())
        self.assertEqual(digests(Path(self.market["root"])), self.before)

    def test_new_bars_join_a_month_of_several_row_groups_and_no_stored_row_is_lost(self):
        """#6907: the month passes a row group at a time, each taking in the new rows up to its last key."""
        kinds = ("LAST", "MARK")
        with mock.patch.object(files, "ROW_GROUP", 7), tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(sources, "rest_klines", rest_rows), mock.patch.object(sources, "rest_funding_all", return_value={}):
            directory.seed(self.market, month="2026-11", through="2026-11-02", terms=[], members=[],
                           bars={(symbol, kind): stored(10, 5 if kind == "LAST" else 0) for symbol in ("AAAUSDT", "ZZZUSDT") for kind in kinds})
            root = Path(temporary) / "market"
            # BTCUSDT's minutes follow its stored ones; CCCUSDT, which the market holds none of, lies between two stored contracts.
            preliminary.overlay(self.market, ["BTCUSDT", "CCCUSDT"], (DAY_MS + 5 * MINUTE) * 10**6, (DAY_MS + 20 * MINUTE) * 10**6, [], root)
            written = pq.ParquetFile(root / "bar" / "2026-11.parquet")
            rows = written.read()
        self.assertGreater(pq.ParquetFile(Path(self.market["root"]) / "bar" / "2026-11.parquet").num_row_groups, 8)
        self.assertEqual(list(zip(*(rows[name].to_pylist() for name in ("symbol", "price_type", "ts_open")), strict=True)),
                         [(symbol, kind, DAY_MS + minute * MINUTE) for symbol, minutes in (
                             ("AAAUSDT", range(10)), ("BTCUSDT", range(20)), ("CCCUSDT", range(5, 20)), ("ZZZUSDT", range(10)))
                          for kind in kinds for minute in minutes])

    def test_the_working_market_lies_with_the_locks_and_goes_with_its_comparison(self):
        """#6550: on the shared directory Docker Desktop held a host file open for each of its links."""
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(sources, "rest_klines", rest_rows), \
                mock.patch.object(sources, "rest_funding", return_value=[]):
            output, own = Path(temporary) / "out", Path(temporary) / "own"
            output.mkdir()
            for set_to, parent in ({"TRADE_LOCKS": str(own)}, own), ({"TRADE_LOCKS": ""}, output):
                with self.subTest(parent=parent.name), mock.patch.dict(os.environ, set_to):
                    (rerun.market_place(output) / "bar").mkdir(parents=True)  # a killed comparison's
                    with self.assertRaises(KeyboardInterrupt), preliminary.working(output) as root:
                        self.assertEqual(root.parent, parent)
                        self.assertFalse(root.exists())
                        preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 10 * MINUTE) * 10**6,
                                            [], root)
                        self.assertTrue((root / "instrument.parquet").is_symlink())
                        raise KeyboardInterrupt
                    self.assertFalse([path for path in parent.iterdir() if path.is_dir()])  # the import lock's file stays
        self.assertEqual(digests(Path(self.market["root"])), self.before)

    def test_a_source_that_reads_metrics_has_them_from_rest_without_waiting(self):
        """A comparison beside the runners stops at a rate limit, never waits it out: metrics as the bars."""
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(sources, "rest_klines", rest_rows), \
                mock.patch.object(sources, "rest_funding", return_value=[]), \
                mock.patch.object(preliminary.stored_metrics, "rest_metrics", return_value=[]) as metrics:
            _, fetched = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 20 * MINUTE) * 10**6,
                                             ["metrics"], Path(temporary) / "market")
            # Its month is held all the same, without rows: a replay runs through a contract without metrics.
            entry, = files.entries(files.open_market({"root": Path(temporary) / "market"}, "reader"), "metrics")
            self.assertEqual((entry.symbol, entry.held.rows), ("BTCUSDT", 0))
        metrics.assert_called_once_with("BTCUSDT", DAY_MS, DAY_MS + 20 * MINUTE, patient=False)
        self.assertEqual(fetched["fetched"]["BTCUSDT"]["metrics"], 0)

    def test_an_import_of_another_contract_meanwhile_ends_no_comparison(self):
        """#6630: the real month file is every contract's, and market import replaces it while REST is read."""
        market = files.open_market(self.market, "import")

        def give(symbol: str, at: int) -> None:
            with files.lock(market):
                files.place(market, [files.write_file(market, "metrics", date(2026, 11, 1), symbol, [
                    preliminary.stored_metrics.batch([(symbol, at, "10", "1", "1", "1")])])])
        give("BTCUSDT", DAY_MS)

        def rest(symbol, low, high, patient):
            give("ETHUSDT", DAY_MS)
            return []
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", rest_rows), \
                mock.patch.object(sources, "rest_funding", return_value=[]), mock.patch.object(preliminary.stored_metrics, "rest_metrics", rest):
            profile, _ = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 20 * MINUTE) * 10**6,
                                             ["metrics"], Path(temporary) / "market")
            self.assertEqual([(entry.symbol, entry.held.rows) for entry in files.entries(files.open_market(profile, "reader"), "metrics")],
                             [("BTCUSDT", 1)])
        self.assertEqual([entry.symbol for entry in files.entries(market, "metrics")], ["BTCUSDT", "ETHUSDT"])

    def test_a_ratio_read_from_rest_is_replayed_as_rest_shows_it_and_an_archived_one_as_before(self):
        """#6410: 1000RATSUSDT's row of 2026-12-24 22:35 UTC, whose shares add up to 1.0001, after a stored archive row."""
        market, five = files.open_market(self.market, "import"), 5 * MINUTE
        with files.lock(market):
            files.place(market, [files.write_file(market, "metrics", date(2026, 11, 1), "BTCUSDT", [preliminary.stored_metrics.batch(
                [("BTCUSDT", DAY_MS, "10", "4.16129032", "1.83005800", "1.90065265")])])])
        shown = {"sumOpenInterest": "11", "longShortRatio": "1.7118", "longAccount": "0.6313", "shortAccount": "0.3688"}
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", rest_rows), \
                mock.patch.object(sources, "rest_funding", return_value=[]), \
                mock.patch.object(sources, "_rest", side_effect=lambda path, query, patient: [
                    {**shown, "timestamp": at} for at in range(-(-query["startTime"] // five) * five, query["endTime"] + 1, five)]):
            profile, _ = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 20 * MINUTE) * 10**6,
                                             ["metrics"], Path(temporary) / "market")
            rows = fed.metrics(files.open_market(profile, "reader"), None, "BTCUSDT", DAY_MS * 10**6, (DAY_MS + 20 * MINUTE) * 10**6)
        self.assertEqual([[Decimal(value) for value in row[1:5]] for row in rows],
                         [[Decimal(value) for value in row] for row in (("10", "4.1605", "1.8301", "1.9005"),
                                                                        ("11", "1.7118", "1.7118", "1.7118"))])

    def test_a_source_that_reads_the_premium_index_has_its_settled_closes_from_rest_after_the_stored(self):
        market, five = files.open_market(self.market, "import"), 5 * MINUTE
        with files.lock(market):
            files.place(market, [files.write_file(market, "premium_index", date(2026, 11, 1), "BTCUSDT", index_klines.rows_of(
                "premium_index", "BTCUSDT", (np.array([DAY_MS, DAY_MS + five]), np.array([1, 2]))).to_batches())])
        before, asked = digests(Path(self.market["root"])), []

        def rest(path, parameter, symbol, interval, day_ms, patient=True):
            asked.append((path, symbol, day_ms, patient))
            return [(str(at), "-0.00012345", "60") for at in range(day_ms, day_ms + 24 * 60 * MINUTE, five)]
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", rest_rows), \
                mock.patch.object(sources, "rest_funding", return_value=[]), mock.patch.object(sources, "rest_index_day", rest):
            profile, fetched = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 60 * MINUTE) * 10**6,
                                                   ["premium_index"], Path(temporary) / "market")
            opens, closes = export.index_rows(files.open_market(profile, "reader"), None, "premium_index", "BTCUSDT", DAY_MS,
                                              DAY_MS + 60 * MINUTE)
        self.assertEqual(asked, [("premiumIndexKlines", "BTCUSDT", DAY_MS, False)])
        # The kline opening at :50 closes at :55 and would reach a source at the window's end.
        self.assertEqual((opens.tolist(), closes.tolist()), ([DAY_MS + n * five for n in range(10)], [1, 2] + [-12345] * 8))
        self.assertEqual(fetched["fetched"]["BTCUSDT"]["premium_index"], 8)
        self.assertEqual(digests(Path(self.market["root"])), before)

    def test_a_window_that_ends_just_after_midnight_is_held_whatever_the_index_klines_reach(self):
        """Gate B cuts ten minutes after a UTC midnight, when a source has the premium index only to the day before."""
        end = DAY_MS + DAY + 9 * MINUTE

        def rest(path, parameter, symbol, interval, day_ms, patient=True):
            return [(str(at), "-0.00012345", "60") for at in range(day_ms, day_ms + DAY, 5 * MINUTE)]
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", rest_rows), \
                mock.patch.object(sources, "rest_funding", return_value=[]), mock.patch.object(sources, "rest_index_day", rest):
            profile, _ = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, end * 10**6, ["premium_index"],
                                             Path(temporary) / "market")
            opened = files.open_market(profile, "reader")
            self.assertEqual(files.pool_latest(opened, "premium_index"), {"BTCUSDT": date(2026, 11, 1)})
            market_day, archived = rerun.archive(profile, None, ["BTCUSDT"], DAY_MS * 10**6, end * 10**6)
            self.assertEqual((market_day, len(archived["BTCUSDT"])), ("2026-11-02", 24 * 60 + 9))
            # A month's last day waits for the next month's members, and a market that holds later days names them.
            for through, named in (("2026-11-30", "2026-11-30"), ("2026-10-31", "2026-11-01")):
                self.assertEqual(files.latest_market_day(files.open_market({**profile, "through": through}, "reader")), named)

    def test_a_window_into_a_month_the_market_holds_no_members_of_has_the_runs_own_there(self):
        """#6554: Gate B on the first day of a month, before the import of its members."""
        (Path(self.market["root"]) / "universe_month" / "2026-12.parquet").unlink()
        first, before = date(2026, 12, 1), digests(Path(self.market["root"]))
        end, traded, asked = clock.day_ns(first) + 9 * MINUTE_NS, {"BTCUSDT", "HELDUSDT"}, []

        def daily(price_type, symbol, interval, start_ms, end_ms, now_ms=None, patient=True):
            if interval != "1d":
                return rest_rows(price_type, symbol, interval, start_ms, end_ms, now_ms, patient)
            asked.append((symbol, start_ms, end_ms, patient))
            return [(at, "1", "1", "1", "1", "2" if symbol in traded else "0") for at in range(start_ms, end_ms, DAY)]
        for symbols, held in ((["GONEUSDT", "HELDUSDT"], {"BTCUSDT", "HELDUSDT"}), (["GONEUSDT"], {"BTCUSDT"})):
            asked.clear()
            with self.subTest(symbols=symbols), tempfile.TemporaryDirectory() as temporary, \
                    mock.patch.object(sources, "rest_klines", daily), mock.patch.object(sources, "rest_funding", return_value=[]), \
                    mock.patch.object(sources, "rest_funding_all", return_value={}):
                profile, _ = preliminary.overlay(self.market, symbols, end - 20 * MINUTE_NS, end, [], Path(temporary) / "market")
                found = universe.membership_path(files.open_market(profile, "reader"), "2026-12-01", end)["membership"]
                self.assertEqual({symbol for symbol, intervals in found.items() if intervals[-1][1] > end}, held)
                self.assertEqual(asked, [(symbol, DAY_MS, DAY_MS + 30 * DAY, False) for symbol in sorted({*symbols, "BTCUSDT"})])
        self.assertEqual(digests(Path(self.market["root"])), before)
        # The market itself, or one that holds no month at all, is refused as before.
        assert_refused(self, "UNIVERSE_NOT_COVERING_WINDOW", universe.membership_path,
                       files.open_market({**self.market, "through": "2026-12-01"}, "reader"), "2026-12-01", end)
        (Path(self.market["root"]) / "universe_month" / "2026-11.parquet").unlink()
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", daily), \
                mock.patch.object(sources, "rest_funding", return_value=[]):
            profile, _ = preliminary.overlay(self.market, ["HELDUSDT"], end - 20 * MINUTE_NS, end, [], Path(temporary) / "market")
            assert_refused(self, "UNIVERSE_EMPTY_AT_DAY", universe.membership_path, files.open_market(profile, "reader"),
                           "2026-12-01", end)

    def test_a_contract_the_market_holds_through_the_window_asks_rest_for_nothing(self):
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(sources, "rest_klines", side_effect=AssertionError("asked")), \
                mock.patch.object(sources, "rest_funding", return_value=[]):
            _, fetched = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 10 * MINUTE) * 10**6,
                                             [], Path(temporary) / "market")
        self.assertEqual(fetched["fetched"]["BTCUSDT"]["LAST"], {"from": None, "bars": 0})


    def test_the_klines_the_market_holds_go_on_past_its_last_through_the_window(self):
        """#5119: a source's declared kline period reads the market's klines and, past them, REST's."""
        market = files.open_market(self.market, "import")
        opens = np.arange(3, dtype=np.int64) * 3 * MINUTE + DAY_MS  # three 3m klines over the ten stored minutes
        with files.lock(market):
            files.place(market, [files.write_file(market, "kline", date(2026, 11, 1), "BTCUSDT", klines._rows(
                "BTCUSDT", "3m", {**stored(3), "ts_open": opens}).to_batches())])
        before, asked = digests(Path(self.market["root"])), []

        def rest(price_type, symbol, interval, start_ms, end_ms, now_ms=None, patient=True):
            asked.append((price_type, interval, start_ms, end_ms))
            step = sources.STEP_MS[interval]
            return [(at, "101.0", "101.0", "101.0", "101.0", "0" if price_type == "MARK" else "2", at + step - 1, "0")
                    for at in range(start_ms, end_ms, step)]
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", rest), \
                mock.patch.object(sources, "rest_funding", return_value=[]):
            profile, fetched = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6,
                                                   (DAY_MS + 60 * MINUTE) * 10**6, [], Path(temporary) / "market",
                                                   ("3m", "1h"))
            self.assertIn(("LAST", "3m", DAY_MS + 9 * MINUTE, DAY_MS + 60 * MINUTE), asked)
            self.assertEqual(fetched["fetched"]["BTCUSDT"]["klines"], {"3m": 17})
            found = read.stored_bars(profile, None, "BTCUSDT", "LAST", "3m", "2026-11-01T00:00:00Z",
                                     "2026-11-01T01:00:00Z", None, funding=False)
            self.assertEqual(found["bars"]["count"], 20, "the three stored, then REST's to the window's end")
            asked.clear()
            preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 60 * MINUTE) * 10**6, [],
                                Path(temporary) / "undeclared")
            self.assertEqual([item for item in asked if item[1] != "1m"], [], "no interval the run did not read")
        self.assertEqual(digests(Path(self.market["root"])), before)
        # What Binance gives with each kline comes with it (market.kline_flow), from its own last stored row, only where the
        # market holds any: here of the first of the three stored klines.
        rows = kline_flow.rows_of(series.rows_table([(
            DAY_MS, "100", "100", "100", "100", "5", DAY_MS + 3 * MINUTE - 1, "500", "4", "2", "200")],
            kline_flow.SOURCE_SCHEMA), "BTCUSDT", "3m")
        with files.lock(market):
            files.place(market, [files.write_file(market, "kline_flow", date(2026, 11, 1), "BTCUSDT", rows.to_batches())])

        def full(*args, **kwargs):
            return [(*row[:7], "202.0", "3", "1", "101.0") for row in rest(*args, **kwargs)]
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "rest_klines", full), \
                mock.patch.object(sources, "rest_funding", return_value=[]):
            asked.clear()
            profile, fetched = preliminary.overlay(self.market, ["BTCUSDT"], DAY_MS * 10**6, (DAY_MS + 60 * MINUTE) * 10**6,
                                                   [], Path(temporary) / "market", ("3m", "1h"))
            self.assertIn(("LAST", "3m", DAY_MS + 3 * MINUTE, DAY_MS + 60 * MINUTE), asked)
            self.assertEqual(fetched["fetched"]["BTCUSDT"]["klines"], {"3m": 17})
            copy = files.open_market(profile, "reader")
            found, bars = ([(at, value) for batch in files.read_table(copy, None, table, ["BTCUSDT"], None, None)
                            for at, value in zip(batch["ts_open"].to_pylist(), batch[column].to_pylist(), strict=True)]
                           for table, column in (("kline_flow", "count"), ("kline", "volume")))
            self.assertEqual(found, [(DAY_MS + at * 3 * MINUTE, 3 if at else 4) for at in range(20)])
            self.assertEqual([value for _, value in bars[:4]], [5 * SCALE] * 3 + [2 * 10**4])  # the stored klines stay
        # #5128: the periods the source declares, read on the run's image; one declared with no history is not in the
        # run's warm-up record (engine.history.requests), and the replay streams its klines all the same.
        asked_image = []
        with registration_seams.use(resolve_runtime=lambda ref: {"image_ref": ref},
                                    declared_warmup=lambda identity, source, entry_class: asked_image.append(
                                        (identity["image_ref"], source, entry_class)) or {"1-MINUTE": 0, "3-MINUTE": 2, "1-HOUR": 0, "FUNDING": 3}):
            self.assertEqual(rerun.kline_intervals(b"source", "S", "image"), ("1h", "3m"))
        self.assertEqual(asked_image, [("image", b"source", "S")])

    def test_multi_symbol_funding_sweeps_bulk_and_splits_long_tail_outliers(self):
        """#5169: when many contracts need a short funding tail, _funding sweeps them with one rest_funding_all
        call, while splitting an unarchived long-tail outlier onto per-symbol rest_funding."""
        bulk = [f"S{i}USDT" for i in range(6)]
        outlier = "OUTUSDT"
        end_ms = DAY_MS + 15 * 24 * 60 * MINUTE
        tail_last = end_ms - 24 * 60 * MINUTE  # bulk already stored through day 14; outlier has none
        directory.seed(self.market, month="2026-11", through="2026-11-16",
                       terms=[(s, {"price_increment": "0.1", "size_increment": "0.001"}) for s in (*bulk, outlier)],
                       bars={},
                       funding={s: [(tail_last, Decimal("0.0001"))] for s in bulk},
                       members=[(date(2026, 11, 1), s) for s in (*bulk, outlier)])
        market = files.open_market(self.market, "import")
        fetched: dict = {}
        with files.lock(market), \
                mock.patch.object(sources, "rest_funding_all",
                                  return_value={s: [(end_ms - 60 * MINUTE, "0.0002")] for s in bulk}) as swept, \
                mock.patch.object(sources, "rest_funding",
                                  return_value=[(DAY_MS + 8 * 60 * MINUTE, "0.0003")]) as single:
            preliminary._funding(market, [*bulk, outlier], DAY_MS, end_ms, fetched)
        swept.assert_called_once_with(tail_last + 1, end_ms, patient=False)
        single.assert_called_once_with(outlier, DAY_MS, end_ms, patient=False)
        self.assertEqual(fetched[outlier]["funding"], 1)
        self.assertTrue(all(fetched[s]["funding"] == 1 for s in bulk))


class Clock:
    """One comparison's clock: its readers sleep beside each other, and time passes only once none of them is awake, to
    the first one's waking. `Thread` is the comparison's own (preliminary.threading)."""

    def __init__(self, at: float) -> None:
        self.now, self.turn, self.awake, self.asleep, self.order = at, threading.Condition(), 1, [], itertools.count()
        clock = self

        class Thread(threading.Thread):
            def start(self):
                clock.rest(-1)
                super().start()

            def run(self):
                try:
                    super().run()
                finally:
                    clock.rest(1)

            def join(self, timeout=None):
                clock.rest(1)
                super().join()
                clock.rest(-1)
        self.Thread = Thread

    def rest(self, by: int) -> None:
        with self.turn:
            self.awake -= by
            if not self.awake and self.asleep:
                self.now = max(self.now, self.asleep[0][0])
                while self.asleep and self.asleep[0][0] <= self.now:
                    heapq.heappop(self.asleep)[2] = True
                    self.awake += 1
                self.turn.notify_all()

    def sleep(self, seconds: float) -> None:
        mine = [self.now + seconds, next(self.order), False]
        with self.turn:
            heapq.heappush(self.asleep, mine)
        self.rest(1)
        with self.turn:
            self.turn.wait_for(lambda: mine[2])

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.now + 86_400

    def time_ns(self) -> int:
        return int(self.now * 1e9)


class Limits(unittest.TestCase):
    def test_a_comparison_leaves_open_runs_their_room_in_each_of_binances_limits(self):
        """#6408: klines and MARK klines draw on one weight, the four metrics endpoints on one count; an hourly run's reads
        (engine.metrics) find the whole of theirs, and the comparison reads the rest meanwhile."""
        for minute, answer in (15, 0.05), (42, 0.5):  # as Gate B's, soon after midnight; late, from a slow exchange
            with self.subTest(minute):
                self._leaves_room(DAY_MS / 1000 + minute * 60, answer)

    def _leaves_room(self, begun, answer):
        clock, asked, symbols, hours = Clock(begun), [], [f"A{n}USDT" for n in range(700)], 8

        def get(url, path=None, patient=True):
            parts = urllib.parse.urlsplit(url)
            query = dict(urllib.parse.parse_qsl(parts.query))
            limit, kline = int(query["limit"]), "klines" in parts.path.lower()
            asked.append((clock.now, parts.path, 0 if not kline else 1 if limit < 100 else 2 if limit < 500 else 5 if limit <= 1000 else 10))
            clock.sleep(answer)
            return b"[]" if not kline else json.dumps([[at, *"11110", at + MINUTE - 1, *"0000"] for at in range(
                int(query["startTime"]), int(query["endTime"]), MINUTE)][:limit]).encode()

        market = {"name": "market", "holds": "market", **directory.directory(self.addCleanup)}
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "_get", get), \
                mock.patch.object(sources, "time", clock), mock.patch.object(preliminary, "time", clock, create=True), \
                mock.patch.object(sources, "_NEXT_REST", {}, create=True), mock.patch.object(preliminary, "threading", clock), \
                mock.patch.object(preliminary, "_whole", return_value=SimpleNamespace(temporary=Path(temporary) / "market" / "x")), \
                mock.patch.object(files, "place"):
            _, read = preliminary.overlay(market, symbols, DAY_MS * 10**6, (DAY_MS + hours * 60 * MINUTE) * 10**6,
                                          ["metrics", "premium_index", "index_price"], Path(temporary) / "market")
        asked.sort()  # two readers ask beside each other

        def most(window, drawn):
            held, used, top = [], 0, 0
            for at, path, weight in asked:
                held.append((at, drawn(path, weight)))
                used += held[-1][1]
                while held[0][0] <= at - window:
                    used -= held.pop(0)[1]
                top = max(top, used)
            return top
        self.assertLessEqual(most(60, lambda path, weight: weight), 600)
        self.assertLessEqual(most(300, lambda path, weight: path.startswith("/futures/data")), 501)
        rhythm = METRICS_RHYTHMS["1-HOUR"]
        first = rhythm.offset_ns + PUBLISHED_NS - 5 * MINUTE_NS  # what is asked from here still counts at the run's first read
        self.assertFalse([at for at, path, _ in asked if path.startswith("/futures/data")
                          and first <= at * 1e9 % rhythm.period_ns < rhythm.offset_ns + rhythm.visible_ns])
        self.assertEqual(sum(path.startswith("/futures/data") for _, path, _ in asked), 4 * len(symbols))
        self.assertTrue(all({"metrics", "premium_index", "LAST", "MARK"} <= read["fetched"][symbol].keys() for symbol in symbols))
        self.assertLess(clock.now - begun, 55 * 60)
        silence = max(later[0] - at[0] for at, later in itertools.pairwise(asked))
        self.assertLess(silence, comparisons.SILENT_SECONDS / 2)  # paper.comparisons.watched does not stop it

    def test_a_refusal_of_either_reader_ends_the_other_before_its_next_request(self):
        """The metrics' requests go beside the others': Binance's refusal of one kind is the comparison's end, and a
        request of the other kind after it could turn a 429 into a ban."""
        for refused_path in ("/futures/data/", "/fapi/v1/markPriceKlines"):
            with self.subTest(refused_path):
                clock, asked, ended = Clock(DAY_MS / 1000 + 15 * 60), [], []

                def get(url, path=None, patient=True, refused_path=refused_path, clock=clock, asked=asked, ended=ended):
                    parts = urllib.parse.urlsplit(url)
                    query = dict(urllib.parse.parse_qsl(parts.query))
                    asked.append((clock.now, parts.path))
                    clock.sleep(0.05)
                    if refused_path in parts.path and sum(refused_path in path for _, path in asked) == 7:
                        ended.append(clock.now)
                        raise Refusal("SOURCE_UNREACHABLE", "HTTP 429", (url,))
                    return b"[]" if "klines" not in parts.path.lower() else json.dumps([[at, *"11110", at + MINUTE - 1, *"0000"] for at in range(
                        int(query["startTime"]), int(query["endTime"]), MINUTE)][:int(query["limit"])]).encode()
                market = {"name": "market", "holds": "market", **directory.directory(self.addCleanup)}
                with tempfile.TemporaryDirectory() as temporary, mock.patch.object(sources, "_get", get), \
                        mock.patch.object(sources, "time", clock), mock.patch.object(preliminary, "time", clock, create=True), \
                        mock.patch.object(sources, "_NEXT_REST", {}), mock.patch.object(preliminary, "threading", clock), \
                        mock.patch.object(preliminary, "_whole", return_value=SimpleNamespace(temporary=Path(temporary) / "market" / "x")), \
                        mock.patch.object(files, "place"):
                    error = refused(preliminary.overlay, market, [f"A{n}USDT" for n in range(40)], DAY_MS * 10**6,
                                    (DAY_MS + 8 * 60 * MINUTE) * 10**6, ["metrics"], Path(temporary) / "market", error=Refusal)
                self.assertEqual(str(error), "SOURCE_UNREACHABLE: HTTP 429")  # Binance's, not the other reader's
                self.assertTrue(any(refused_path not in path for _, path in asked))  # the other reader was at work
                self.assertFalse([path for at, path in asked if at > ended[0]])
                self.assertIs(sources.stopped(), False)  # the next comparison of the process asks again

    def test_an_impatient_request_stops_at_a_rate_limit_without_waiting(self):
        response = SimpleNamespace(status=429, headers={"Retry-After": "60"}, read=lambda *_: b"", will_close=False)
        connection = SimpleNamespace(request=lambda *args, **kwargs: None, getresponse=lambda: response)
        with mock.patch.object(sources, "_connection", return_value=connection), \
                mock.patch.object(sources.time, "sleep", side_effect=AssertionError("waited")):
            self.assertEqual(refused(sources._get, f"{sources.REST}/fapi/v1/klines", patient=False,
                                     error=Refusal).code,
                             "SOURCE_UNREACHABLE")


if __name__ == "__main__":
    unittest.main()
