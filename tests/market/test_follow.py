"""The unattended market upkeep: which days and months a round imports, how each refusal is sorted, the status
and the healthcheck; importers stood in for, or throwaway market directories; no
active market or real network."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from engine import load, run
from engine.config import Refusal as RunnerRefusal, parse_window, utc_text
from market import (archives, export, files, follow, health, kline_flow, klines, metrics, scope as ranges, sources, store,
                    tradeimport, universe)
from shared import clock
from shared.errors import Refusal
from tests.market.directory import directory, dropped, forged, read, seed, seed_klines
from tests.market.exchange import Exchange, day_ms, serving, two_sided_trades
from tests.market.test_aggtrades import archive
from tests.market.test_gapfill import raw_archive
from tests.market.test_metrics import JAN, START, day_text, put
from tests.helpers import refused


FEB = date(2025, 2, 1)


def days_of(first: date, through: date) -> set[date]:
    """The days from `first` before `through`."""
    return {first + timedelta(days=count) for count in range((through - first).days)}


def scope(symbols=("BTCUSDT",), **kw) -> follow.Scope:
    return follow.Scope(list(symbols), JAN, JAN, JAN, **kw)


def at(day: date, hour=0, minute=40) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


MAR, APR = date(2025, 3, 1), date(2025, 4, 1)


def refusal(code: str, *missing: str) -> Refusal:
    return Refusal(code, f"refused {code}", missing)


def entries(*symbols: str) -> dict:
    return {symbol: {"rows": 0} for symbol in symbols}


class SortTests(unittest.TestCase):
    def test_each_refusal_retries_or_stops_its_contract_its_kind_or_everything(self):
        for kind, code, expected in (
                ("trades", "ARCHIVE_NOT_PUBLISHED", "retry"), ("trades", "CONCURRENT_IMPORT", "retry"),
                ("trades", "CHECKSUM_MISMATCH", "retry"), ("metrics", "MONTH_EXISTS", "retry"),
                ("bars", "MONTH_EXISTS", "kind"),
                ("bars", "UNIVERSE_CHANGED", "kind"), ("bars", "DATA_TESTS_FAILED", "all"),
                ("trades", "SCALE_LOSS", "contract"),
                ("trades", "SEQUENCE_GAP", "contract")):
            with self.subTest(kind=kind, code=code):
                self.assertEqual(follow.sort(kind, refusal(code)), expected)
        # An error without a code (a full disk) stops instead of downloading gigabytes again every hour.
        self.assertEqual(follow.sort("trades", OSError(28, "No space left on device")), "contract")


class MonthTests(unittest.TestCase):
    def test_bars_start_at_the_first_month_reach_back_to_it_and_stop_at_a_month_missing_between(self):
        self.assertEqual(follow.bar_months({}, JAN, date(2025, 3, 3)), (JAN, FEB))
        self.assertEqual(follow.bar_months({MAR: APR}, JAN, date(2025, 5, 3)), (FEB, MAR))
        self.assertEqual(follow.bar_months({JAN: FEB, MAR: APR}, JAN, date(2025, 5, 3)), (FEB, MAR))


class KlineDueTests(unittest.TestCase):
    def test_an_interval_is_due_until_its_latest_kline_closes_at_the_minutes_end(self):
        hour, low, end = 3_600_000, day_ms(JAN), day_ms(FEB)
        held = {"BTCUSDT": {"1h": end - hour, "1d": end - 2 * 86_400_000}, "ETHUSDT": {"1h": end - 2 * hour}}
        contracts = {"BTCUSDT": end, "ETHUSDT": end, "SOLUSDT": end}
        self.assertEqual(klines.due(held, contracts, ["1h", "1d"], low, end, {}),
                         {"BTCUSDT": ["1d"], "ETHUSDT": ["1h", "1d"], "SOLUSDT": ["1h", "1d"]})
        # A contract imported at this end already is not asked again.
        self.assertEqual(klines.due(held, {"ETHUSDT": end}, ["1h"], low, end, {"ETHUSDT": end}), {})

    def test_a_contract_whose_minutes_stop_early_is_not_due_again_after_a_restart(self):
        """A contract delisted mid-month holds its klines through its last minute, and a month whose bars hold six
        hours has no whole day yet: neither is due again with no memory (#5540: 27 such months imported again at each
        restart)."""
        hour, day, low, end = 3_600_000, 86_400_000, day_ms(JAN), day_ms(FEB)
        delisted = low + 10 * day + 5 * hour + 60_000  # its last minute opens at 05:00 on the 11th
        held = {"OLDUSDT": {"1h": low + 10 * day + 4 * hour, "1d": low + 9 * day}}
        contracts = {"OLDUSDT": delisted, "NEWUSDT": end}
        self.assertEqual(klines.due(held, contracts, ["1h", "1d"], low, end, {}),
                         {"NEWUSDT": ["1h", "1d"]})
        early = {"NEWUSDT": {"1h": low + 5 * hour}}
        self.assertEqual(klines.due(early, {"NEWUSDT": low + 6 * hour}, ["1h", "1d"], low, low + 6 * hour, {}),
                         {})

    def test_a_conflict_of_one_interval_skips_that_interval_and_keeps_the_others(self):
        """BTCUSDT's stored minutes of 2023-11-10 16:00 differ from Binance's hour (#5091): its 1d klines still import."""
        calls = []

        def gather(market, month, cache, symbol, intervals, log):
            calls.append(list(intervals))
            if "4h" in intervals:
                raise refusal("SOURCE_CONFLICT")
            return SimpleNamespace(report={"intervals": {interval: {"rows": 1} for interval in intervals}})
        memory, kinds = follow.Memory(), {}
        with patch.object(follow.files, "open_market"), patch.object(follow.klines, "held", return_value={}), \
                patch.object(follow.klines, "bar_contracts", return_value={"BTCUSDT": day_ms(FEB)}), \
                patch.object(follow.klines, "gather", side_effect=gather), patch.object(follow.klines, "write", return_value=[]):
            follow._klines({}, {"bars": {JAN: FEB}}, Path("."), memory, lambda line: None, kinds)
            self.assertEqual((len(calls), calls[1:]), (10, [[interval] for interval in klines.PREPARED]))
            self.assertEqual(memory.skipped, {("klines", "BTCUSDT 4h"): [JAN]})
            self.assertEqual((kinds["1d"]["rows"], kinds["4h"]["rows"]), (1, 0))
            follow._klines({}, {"bars": {JAN: FEB}}, Path("."), memory, lambda line: None, kinds)
        self.assertEqual(len(calls), 10)  # imported at this end already: not asked again

    def test_a_month_without_minutes_skips_every_interval_at_once(self):
        """BARS_NOT_HELD refuses before any interval: it is not met again interval by interval, nor in a later round."""
        calls = []

        def gather(market, month, cache, symbol, intervals, log):
            calls.append(list(intervals))
            raise refusal("BARS_NOT_HELD")
        memory = follow.Memory()
        with patch.object(follow.files, "open_market"), patch.object(follow.klines, "held", return_value={}), \
                patch.object(follow.klines, "bar_contracts", return_value={"BTCUSDT": day_ms(FEB)}), \
                patch.object(follow.klines, "gather", side_effect=gather), patch.object(follow.klines, "write", return_value=[]):
            for _ in range(2):
                follow._klines({}, {"bars": {JAN: FEB}}, Path("."), memory, lambda line: None, {})
        self.assertEqual(calls, [list(klines.PREPARED)])
        self.assertEqual(memory.skipped, {("klines", f"BTCUSDT {interval}"): [JAN] for interval in klines.PREPARED})

    def test_the_prepared_intervals_and_any_held_one_are_kept(self):
        self.assertEqual(klines.wanted_intervals({JAN: {"BTCUSDT": {"5m": 0}}}),
                         ["5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d"])


class MonthlyTests(unittest.TestCase):
    """aggTrades by closed month, with the archive downloads and the importer stood in for."""

    def setUp(self):
        self.calls: list[tuple] = []
        self.refusals: dict[tuple, list[Exception]] = {}
        self.unpublished: set[tuple] = set()
        self.months: dict[tuple, set[date]] = {}
        self.cleared: list[tuple] = []
        self.broken: set[tuple] = set()
        for name, side in (("published", lambda profile, cache, symbol, month, earlier: (symbol, month) not in self.unpublished),
                           ("import_month", self.importing), ("_held", self.listed),
                           ("clear", lambda cache, symbol, month: self.cleared.append((symbol, month))),
                           ("republished", lambda cache, symbol, month, earlier: True),
                           ("sound", lambda profile, cache, symbol, month, earlier: (symbol, month) not in self.broken)):
            stand_in = patch.object(follow if name == "_held" else tradeimport, name, side_effect=side)
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def listed(self, profile, symbols):
        return {symbol: set(self.months.get(symbol, ())) for symbol in symbols}

    def holding(self, *months, symbols=("BTCUSDT", "ETHUSDT")):
        for symbol in symbols:
            self.months[symbol] = set(months)

    def importing(self, profile, month, cache, symbols, log):
        self.calls.append((month, tuple(symbols)))
        done = {}
        for symbol in symbols:
            pending = self.refusals.get((symbol, month))
            if pending:
                exc = pending.pop(0)
                raise exc
            self.months.setdefault(symbol, set()).add(month)
            done[symbol] = {"rows": 10}
        return {"per_symbol": done, "rows": 10 * len(done)}

    def run_months(self, today, memory=None, symbols=("BTCUSDT", "ETHUSDT")):
        memory = memory or follow.Memory()
        found = entries(*symbols)
        follow._monthly({}, JAN, list(symbols), Path("."), memory, today, lambda _: None, found)
        return found, memory

    def test_only_closed_months_are_imported_one_call_per_month(self):
        self.holding(JAN)
        found, _ = self.run_months(date(2025, 4, 2))
        self.assertEqual(self.calls, [(FEB, ("BTCUSDT", "ETHUSDT")), (MAR, ("BTCUSDT", "ETHUSDT"))])
        self.assertEqual(found["BTCUSDT"]["rows"], 20)
        self.calls.clear()
        self.holding(JAN, FEB)
        self.run_months(date(2025, 3, 31))  # March has not closed
        self.assertEqual(self.calls, [])

    def test_the_eve_is_waited_for_only_once_the_contract_holds_an_earlier_month(self):
        self.run_months(date(2025, 3, 2), symbols=("BTCUSDT",))  # as the importer requires it
        self.assertEqual([call.args[3:] for call in tradeimport.published.call_args_list], [(JAN, False), (FEB, True)])

    def test_a_month_not_fully_published_waits_and_one_long_closed_is_passed_over(self):
        self.holding(JAN)
        self.unpublished.add(("ETHUSDT", FEB))
        self.run_months(date(2025, 3, 2))
        self.assertEqual(self.calls, [(FEB, ("BTCUSDT",))])
        self.calls.clear()
        self.holding(JAN)
        late = MAR + timedelta(days=follow.GIVE_UP_DAYS)
        _, memory = self.run_months(late)
        self.assertEqual(memory.skipped, {("trades", "ETHUSDT"): [FEB]})
        self.assertEqual(self.calls[:2], [(FEB, ("BTCUSDT",)), (MAR, ("BTCUSDT", "ETHUSDT"))])
        self.unpublished.add(("ETHUSDT", MAR))  # the month after is not out either: only the age passes February over
        for today, skipped in ((late - timedelta(days=1), {}), (late, {("trades", "ETHUSDT"): [FEB]})):
            self.holding(JAN)
            _, memory = self.run_months(today)
            self.assertEqual(memory.skipped, skipped, today)

    def test_a_month_not_out_is_passed_over_once_the_closed_month_after_it_is_wholly_out(self):
        self.holding(JAN)
        self.unpublished.add(("ETHUSDT", FEB))
        self.unpublished.add(("ETHUSDT", MAR))
        _, memory = self.run_months(APR)  # March closed, but it has a day missing too
        self.assertEqual(memory.skipped, {})
        self.assertEqual(self.calls[:2], [(FEB, ("BTCUSDT",)), (MAR, ("BTCUSDT",))])
        self.calls.clear()
        self.holding(JAN)
        self.unpublished.discard(("ETHUSDT", MAR))
        _, memory = self.run_months(APR)
        self.assertEqual(memory.skipped, {("trades", "ETHUSDT"): [FEB]})
        self.assertEqual(self.calls[:2], [(FEB, ("BTCUSDT",)), (MAR, ("BTCUSDT", "ETHUSDT"))])

    def test_a_refused_group_reads_which_contracts_were_written_and_retries_the_rest_one_by_one(self):
        self.holding(JAN)
        self.refusals[("ETHUSDT", FEB)] = [refusal("SOURCE_UNREACHABLE")]
        found, memory = self.run_months(date(2025, 3, 2))
        self.assertEqual(self.calls, [(FEB, ("BTCUSDT", "ETHUSDT")), (FEB, ("ETHUSDT",))])
        self.assertEqual((found["ETHUSDT"]["rows"], memory.stopped), (10, {}))

    def test_a_sequence_gap_downloads_the_month_again_once_then_skips_it(self):
        self.holding(JAN, symbols=("BTCUSDT",))
        gap = refusal("SEQUENCE_GAP", "BTCUSDT 2025-02-09")
        self.refusals[("BTCUSDT", FEB)] = [gap, gap]
        found, memory = self.run_months(date(2025, 4, 2), symbols=("BTCUSDT",))
        self.assertEqual(self.calls, [(FEB, ("BTCUSDT",))] * 2 + [(MAR, ("BTCUSDT",))])
        self.assertEqual((self.cleared, memory.skipped, memory.stopped), ([("BTCUSDT", FEB)], {("trades", "BTCUSDT"): [FEB]}, {}))
        self.assertEqual(found["BTCUSDT"]["rows"], 10)
        # The next round passes the skipped month by, so a gap never makes the follower poll it every hour.
        self.calls.clear()
        self.holding(JAN, symbols=("BTCUSDT",))
        self.run_months(date(2025, 3, 20), memory, ("BTCUSDT",))
        self.assertEqual(self.calls, [])
        self.holding(date(2024, 12, 1), symbols=("BTCUSDT",))  # nor when it reaches it from the month before
        self.run_months(date(2025, 3, 20), memory, ("BTCUSDT",))
        self.assertEqual(self.calls, [(JAN, ("BTCUSDT",))])

    def test_a_day_that_does_not_parse_is_read_again_once_when_binance_republished_an_archive(self):
        """A cached copy agrees with its own checksum, so nothing else fetches it again, a restart included (#6790)."""
        for code, answers, calls in (("SOURCE_SHAPE", True, 2), ("SCALE_LOSS", True, 2), ("SOURCE_SHAPE", False, 1),
                                     ("SOURCE_SHAPE", None, 1), ("SOURCE_SHAPE", refusal("SOURCE_UNREACHABLE"), 1)):
            with self.subTest(code=code, answers=answers), patch.object(follow.sources, "republished",
                              **({"side_effect": answers} if isinstance(answers, Exception) else {"return_value": answers})):
                self.calls.clear()
                self.holding(JAN, symbols=("BTCUSDT",))
                self.refusals[("BTCUSDT", FEB)] = [refusal(code, "BTCUSDT 2025-02-09")] * 3
                _, memory = self.run_months(date(2025, 3, 2), symbols=("BTCUSDT",))
                self.assertEqual((len(self.calls), memory.stopped[("trades", "BTCUSDT")]["code"]), (calls, code))

    def test_a_gap_on_the_eve_stops_the_contract_since_skipping_the_month_cannot_help(self):
        self.holding(JAN, symbols=("BTCUSDT",))
        self.refusals[("BTCUSDT", FEB)] = [refusal("SEQUENCE_GAP", "BTCUSDT 2025-01-31")]
        _, memory = self.run_months(date(2025, 4, 2), symbols=("BTCUSDT",))
        self.assertEqual((memory.stopped[("trades", "BTCUSDT")]["code"], memory.skipped), ("SEQUENCE_GAP", {}))
        self.assertEqual(len(self.calls), 1)

    def test_retries_stops_of_a_contract_and_stops_of_everything(self):
        self.holding(JAN)
        self.refusals[("BTCUSDT", FEB)] = [refusal("CONCURRENT_IMPORT")] * 2  # the group's call, then its own
        self.refusals[("ETHUSDT", FEB)] = [refusal("SCALE_LOSS", "ETHUSDT 2025-02-03")]  # a day of the month, but no gap
        found, memory = self.run_months(date(2025, 3, 2))
        self.assertEqual((found["BTCUSDT"]["retry"]["code"], list(memory.stopped)), ("CONCURRENT_IMPORT",
                                                                                     [("trades", "ETHUSDT")]))
        self.holding(JAN)
        self.refusals[("BTCUSDT", FEB)] = [refusal("DATA_TESTS_FAILED")] * 2
        _, memory = self.run_months(date(2025, 3, 2))
        self.assertEqual(list(memory.stopped), ["*"])
        self.assertEqual(self.calls[-1], (FEB, ("BTCUSDT",)))  # nothing after a refusal of the whole market

    def test_holes_are_tried_once_when_their_archives_are_new_or_republished(self):
        self.holding(JAN, APR, symbols=("BTCUSDT",))
        found = entries("BTCUSDT")
        memory = follow.Memory()
        self.refusals[("BTCUSDT", MAR)] = [refusal("SEQUENCE_GAP", "BTCUSDT 2025-03-05")]
        follow._holes({}, JAN, ["BTCUSDT"], Path("."), memory, lambda _: None, found)
        self.assertEqual(self.calls, [(FEB, ("BTCUSDT",)), (MAR, ("BTCUSDT",))])
        self.assertEqual((found["BTCUSDT"]["filled"], memory.stopped), (["2025-02"], {}))
        self.calls.clear()
        self.holding(JAN, APR, symbols=("BTCUSDT",))
        with patch.object(tradeimport, "republished", return_value=False):
            follow._holes({}, JAN, ["BTCUSDT"], Path("."), memory, lambda _: None, entries("BTCUSDT"))
        self.assertEqual(self.calls, [])
        # A gap still in the archives is found outside the lock: no import call.
        self.broken.add(("BTCUSDT", MAR))
        follow._holes({}, JAN, ["BTCUSDT"], Path("."), memory, lambda _: None, entries("BTCUSDT"))
        self.assertEqual(self.calls, [(FEB, ("BTCUSDT",))])


class RepublishedTests(unittest.TestCase):
    def test_a_day_not_cached_leaves_no_later_day_stale(self):
        keys = tradeimport.archive_keys("BTCUSDT", FEB, False)
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            for key in keys[1:]:
                target, checksum = sources._cached(cache, key)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"held")
                checksum.write_text("aa  held")

            def remote(url):
                return b"bb  new" if url.endswith(keys[-1] + ".CHECKSUM") else b"aa  held"
            with patch.object(sources, "_get", side_effect=remote):
                self.assertTrue(tradeimport.republished(cache, "BTCUSDT", FEB, False))
                self.assertEqual([key for key in keys if not sources._cached(cache, key)[0].exists()],
                                 [keys[0], keys[-1]])
                for key in (keys[0], keys[-1]):
                    sources._cached(cache, key)[1].write_text("bb  new" if key == keys[-1] else "aa  held")
                self.assertFalse(tradeimport.republished(cache, "BTCUSDT", FEB, False))


class EvictTests(unittest.TestCase):
    """The archive cache keeps only what a later import reads: on a temporary cache, against a listing of what the
    market holds."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="follow-evict-")
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)

    def cached(self, *keys: str) -> list[str]:
        for key in keys:
            target, checksum = sources._cached(self.cache, key)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"zip")
            checksum.write_text("aa  " + target.name)
        return list(keys)

    def left(self) -> set[str]:
        root = self.cache / sources.UM
        return {str(path.relative_to(self.cache)) for path in root.rglob("*") if path.is_file()}

    def test_archives_the_market_holds_are_dropped_and_those_a_later_import_reads_stay(self):
        trades = lambda symbol, day: sources.aggtrades_key(symbol, day)
        bars = lambda kind, period: (f"{sources.UM}/{'daily' if len(period) == 10 else 'monthly'}/{kind}/BTCUSDT/"
                                     + ("" if kind == "fundingRate" else "1m/")
                                     + (f"BTCUSDT-fundingRate-{period}.zip" if kind == "fundingRate"
                                        else f"BTCUSDT-1m-{period}.zip"))
        spent = self.cached(
            trades("BTCUSDT", "2025-01-01"), trades("BTCUSDT", "2025-01-30"),
            trades("BTCUSDT", "2025-01-31"),  # January's last day: February, its next import, is held
            trades("BTCUSDT", "2025-02-10"), sources.trades_key("BTCUSDT", "2025-02-10"),  # and its raw trades
            sources.metrics_key("BTCUSDT", "2025-01-05"),
            bars("klines", "2025-01"), bars("markPriceKlines", "2025-01"), bars("fundingRate", "2025-01"),
            bars("klines", "2025-01-31"), f"{sources.UM}/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2025-01.zip")
        kept = self.cached(
            trades("BTCUSDT", "2025-02-28"),  # the eve of March, not yet imported
            trades("BTCUSDT", "2025-03-01"), sources.trades_key("BTCUSDT", "2025-03-01"),  # an open or hole month
            trades("ETHUSDT", "2025-01-01"),  # a contract holding nothing
            sources.metrics_key("BTCUSDT", "2025-01-06"),  # a day not held
            bars("klines", "2025-02"), bars("klines", "2025-02-27"),  # the bars' latest month: read again
            f"{sources.UM}/monthly/klines/BTCUSDT/15m/BTCUSDT-15m-2025-01.zip",  # #5126: no 15m klines held yet
            f"{sources.UM}/daily/aggTrades/BTCUSDT/notes.zip")
        partial = self.cache / sources.aggtrades_key("BTCUSDT", "2025-01-02")
        partial = partial.with_name(partial.name + ".part")
        partial.write_bytes(b"downloading")
        listing = {"trades": {"BTCUSDT": {JAN, FEB}}, "metrics_days": lambda symbol, month: {date(2025, 1, 5)},
                   "bars": {JAN: FEB, FEB: date(2025, 2, 28)}, "klines": lambda month: {"BTCUSDT": {"1h": 0}}}
        size = sum(path.stat().st_size for key in spent for path in sources._cached(self.cache, key))
        self.assertEqual(archives.evict(self.cache, listing), size)
        self.assertEqual(self.left(), {key + suffix for key in kept for suffix in ("", ".CHECKSUM")}
                         | {str(partial.relative_to(self.cache))})

    def test_a_holes_archives_and_its_eve_stay_for_its_retry(self):
        # January and March held, February a hole: January's last day is February's eve.
        keys = self.cached(*(sources.aggtrades_key("BTCUSDT", day) for day in ("2025-01-31", "2025-02-01",
                                                                                "2025-02-28", "2025-03-31")))
        archives.evict(self.cache, {"trades": {"BTCUSDT": {JAN, MAR, APR}}, "metrics": {}, "bars": {}})
        self.assertEqual(self.left(), {key + suffix for key in keys[:3] for suffix in ("", ".CHECKSUM")})


class SpendTests(unittest.TestCase):
    def test_each_month_imported_drops_its_archives_before_the_next_one_downloads(self):
        # A round catching up February and March: February's spent archives go before March's download.
        calls = []
        with patch.object(follow, "_held", return_value={"BTCUSDT": set()}), \
                patch.object(tradeimport, "published", side_effect=lambda *a: calls.append(("download", a[3])) or True), \
                patch.object(tradeimport, "import_month", return_value={"per_symbol": {"BTCUSDT": {"rows": 1}}}):
            follow._monthly({}, FEB, ["BTCUSDT"], Path("/nonexistent"), follow.Memory(), date(2025, 4, 2),
                            None, entries("BTCUSDT"), lambda: calls.append(("spend", None)))
        self.assertEqual(calls, [("download", FEB), ("spend", None), ("download", MAR), ("spend", None)])


class BarsTests(unittest.TestCase):
    def setUp(self):
        self.ready: set[date] = set()
        self.calls: list[date] = []
        for name, side in (("_bars_ready", lambda cache, symbols, day: day in self.ready),):
            stand_in = patch.object(follow, name, side_effect=side)
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def importing(self, profile, month, cache, symbols=None, log=print):
        self.calls.append((month, symbols))
        end = min(clock.next_month(month), self.today)
        return {"month": f"{month:%Y-%m}", "through": end.isoformat(), "rows": 1, "funding_rows": 0,
                "universe_members": ["BTCUSDT"]}

    def run_bars(self, through: date, today: date, bar_symbols=None, members=None):
        self.today = today
        self.calls = []
        listing = {"bars": {JAN: through}, "members": members or {JAN: ["BTCUSDT"]}}
        entry = {"rows": 0}
        with patch.object(store, "import_month", side_effect=self.importing):
            follow._bars({}, listing, scope(bar_symbols=bar_symbols), Path("."), today, lambda _: None, entry)
        return [month for month, _ in self.calls]

    def test_a_month_is_finished_once_its_last_day_is_archived_then_the_next_month_starts(self):
        self.assertEqual(self.run_bars(date(2025, 1, 31), FEB), [])  # Jan 31's archives are not out
        self.ready.add(date(2025, 1, 31))
        self.assertEqual(self.run_bars(date(2025, 1, 31), FEB), [JAN, FEB])  # then February's members, on its first day
        self.ready.add(FEB)
        self.assertEqual(self.run_bars(date(2025, 1, 31), date(2025, 2, 2)), [JAN, FEB])

    def test_a_held_last_closed_day_imports_nothing_and_a_late_month_end_is_finished_after_lag_days(self):
        self.assertEqual(self.run_bars(date(2025, 1, 20), date(2025, 1, 20)), [])
        self.assertEqual(self.run_bars(date(2025, 1, 10), date(2025, 1, 20)), [])  # Jan 19 is not out yet
        self.ready.add(date(2025, 1, 19))
        self.assertEqual(self.run_bars(date(2025, 1, 10), date(2025, 1, 20)), [JAN])
        # Jan 31 never comes out: LAG_DAYS after it closed January is finished anyway (its last day from REST),
        # and February waits for its own last closed day.
        late = FEB + timedelta(days=follow.LAG_DAYS + 1)
        self.assertEqual(self.run_bars(date(2025, 1, 10), late), [JAN])

    def test_only_a_day_closed_within_lag_days_asks_for_its_daily_archives(self):
        asked: list[date] = []
        with patch.object(follow, "_bars_ready", side_effect=lambda cache, symbols, day: asked.append(day) or False):
            self.assertEqual(self.run_bars(date(2025, 1, 10), date(2025, 3, 10)), [JAN, FEB])
        self.assertEqual(asked, [date(2025, 3, 9)])

    def test_a_months_first_day_imports_its_members_once(self):
        self.assertEqual(self.run_bars(FEB, FEB), [FEB])
        self.assertEqual(self.run_bars(FEB, FEB, members={JAN: ["BTCUSDT"], FEB: ["BTCUSDT"]}), [])
        self.assertEqual(self.run_bars(date(2025, 1, 20), date(2025, 1, 20)), [])  # within a month, no such import

    def test_the_import_gets_the_deployments_contracts(self):
        self.ready.add(date(2025, 1, 19))
        self.run_bars(date(2025, 1, 10), date(2025, 1, 20), ["BTCUSDT", "ETHUSDT"])
        self.assertEqual(self.calls, [(JAN, ["BTCUSDT", "ETHUSDT"])])


class AdditionTests(unittest.TestCase):
    """#5841: a contract added to the bar list is imported into each stored month holding none of its bars, and until
    then the bars are not caught up."""

    def test_each_month_lacking_a_contract_gets_it_and_the_bars_are_caught_up_only_after(self):
        held = {JAN: {"BTCUSDT"}, FEB: {"BTCUSDT"}, MAR: {"BTCUSDT"}}
        calls = []

        def adding(profile, month, cache, symbols, log=print):
            calls.append((month, symbols))
            rows = 0 if month == MAR else 10  # ETHUSDT has no March rows: tried once, never again
            held[month] |= set(symbols) if rows else set()
            return {"rows": rows, "funding_rows": 0, "per_symbol": {"ETHUSDT": {"rows": rows}},
                    "universe_filled": {f"{clock.next_month(month):%Y-%m}": ["BTCUSDT", "ETHUSDT"]}}

        today, memory = date(2025, 3, 20), follow.Memory()
        listing = {"bars": {JAN: FEB, FEB: MAR, MAR: today}, "members": {}}
        bars = follow.Scope(["BTCUSDT"], JAN, JAN, JAN, bar_symbols=["BTCUSDT", "ETHUSDT"])
        later = follow.Scope(["BTCUSDT"], FEB, FEB, FEB, bar_symbols=["BTCUSDT", "ETHUSDT"])

        def state(scoped):
            kinds = {"bars": {follow.BARS: {"rows": 0}}}
            follow._states({**listing, "lacking": follow._lacking({}, listing, scoped, memory)}, scoped, memory,
                           at(today), kinds)
            return kinds["bars"][follow.BARS]

        with patch.object(files, "open_market"), patch.object(store, "month_contracts",
                                                               side_effect=lambda market, month: set(held[month])), \
                patch.object(store, "add_contracts", side_effect=adding), \
                patch.object(follow, "_bars_ready", return_value=True):
            self.assertEqual(state(later)["contracts_missing"], {"2025-02": ["ETHUSDT"], "2025-03": ["ETHUSDT"]})  # from bars_from
            entry = state(bars)
            self.assertEqual((entry["state"], entry["contracts_missing"]),
                             ("lagging", {"2025-01": ["ETHUSDT"], "2025-02": ["ETHUSDT"], "2025-03": ["ETHUSDT"]}))
            self.assertTrue(follow._additions({}, listing, bars, Path("."), memory, today, lambda _: None, entry))
            self.assertEqual(calls, [(JAN, ["ETHUSDT"]), (FEB, ["ETHUSDT"]), (MAR, ["ETHUSDT"])])
            self.assertEqual(listing["members"], {FEB: ["BTCUSDT", "ETHUSDT"], MAR: ["BTCUSDT", "ETHUSDT"],
                                                  APR: ["BTCUSDT", "ETHUSDT"]})
            self.assertTrue(follow._additions({}, listing, bars, Path("."), memory, today, lambda _: None, entry))
            self.assertEqual(len(calls), 3)
            entry = state(bars)
            self.assertEqual((entry["state"], entry["contracts_missing"]), ("caught_up", {}))
            self.assertEqual(state(follow.Scope(["BTCUSDT"], JAN, JAN, JAN))["contracts_missing"], {})  # every contract

    def test_a_running_round_shows_the_contracts_it_is_adding_before_it_adds_them(self):
        """#5887: the running status holds each kind's opening state, contracts_missing included, beside the last
        round's klines, and the round's end replaces it."""
        held = {JAN: {"BTCUSDT"}, FEB: {"BTCUSDT"}}
        today = date(2025, 3, 2)

        def adding(profile, month, cache, symbols, log=print):
            held[month] |= set(symbols)
            return {"rows": 1, "funding_rows": 0, "per_symbol": {}, "universe_filled": {}}

        bars = follow.Scope(["BTCUSDT"], JAN, JAN, JAN, bar_symbols=["BTCUSDT", "ETHUSDT"])
        listing = lambda profile, scoped: {"bars": {JAN: FEB, FEB: today}, "members": {}, "trades": {"BTCUSDT": {JAN, FEB}},
                                           "metrics": {"BTCUSDT": days_of(JAN, today), "ETHUSDT": set()},
                                           "metrics_from": {"ETHUSDT": JAN}}  # a contract the round keeps beyond the scope
        with tempfile.TemporaryDirectory() as temp, patch.object(follow, "_listings", side_effect=listing), patch.object(follow, "_behind", return_value={}), \
                patch.object(files, "open_market"), patch.object(store, "month_contracts",
                                                                 side_effect=lambda market, month: set(held[month])), \
                patch.object(store, "add_contracts", side_effect=adding), patch.object(follow, "_bars_ready", return_value=True), \
                patch.object(follow, "_bars"), patch.object(follow, "_klines"), patch.object(follow, "_monthly"), \
                patch.object(follow, "_round_index_klines"), patch.object(klines, "bar_contracts", return_value={}), \
                patch.object(follow.metrics, "fetched", return_value=(False, False, None)), patch.object(follow, "_holes"):
            path = Path(temp) / "status.json"
            running = {"at": "2025-03-01T00:00:00+00:00", "running_since": at(today).isoformat(),
                       "kinds": {"klines": {"*": {"state": "caught_up"}}}}
            opened = []
            real = health.write_status
            with patch.object(health, "write_status", side_effect=lambda at_, status: (opened.append(status), real(at_, status))):
                status, _ = follow._round({}, bars, Path("."), follow.Memory(), at(today), lambda _: None, (path, running))
        self.assertEqual(opened[0]["running_since"], running["running_since"])
        self.assertEqual(opened[0]["kinds"]["klines"], {"*": {"state": "caught_up"}})
        self.assertEqual(opened[0]["kinds"]["bars"][follow.BARS]["contracts_missing"], {"2025-01": ["ETHUSDT"], "2025-02": ["ETHUSDT"]})
        self.assertEqual(opened[0]["kinds"]["metrics"]["ETHUSDT"]["state"], "lagging")  # the pool's contract stays seen
        self.assertEqual(status["kinds"]["bars"][follow.BARS]["contracts_missing"], {})
        # #6548: the state is written again once the step has ended, not at the round's end.
        self.assertEqual(opened[1]["kinds"]["bars"][follow.BARS]["contracts_missing"], {})
        self.assertEqual({item["running_since"] for item in opened}, {running["running_since"]})

    def test_a_month_whose_last_day_is_not_archived_holds_the_bars_back(self):
        listing = {"bars": {JAN: date(2025, 1, 20)}, "members": {}}
        with patch.object(files, "open_market"), patch.object(store, "month_contracts", return_value={"BTCUSDT"}), \
                patch.object(store, "add_contracts") as adding, patch.object(follow, "_bars_ready", return_value=False):
            self.assertFalse(follow._additions({}, listing, scope(bar_symbols=["BTCUSDT", "ETHUSDT"]), Path("."),
                                               follow.Memory(), date(2025, 1, 20), lambda _: None, {"rows": 0}))
        adding.assert_not_called()


class BarsReadyTests(unittest.TestCase):
    def test_a_contract_archived_the_day_before_is_waited_for_and_one_that_stopped_is_not(self):
        archived = {"BTCUSDT": {"2025-01-30", "2025-01-31"}, "ETHUSDT": {"2025-01-30"}, "ADAUSDT": {"2025-01-30"}}

        def daily(cache, kind, symbol, days):
            return {day: Path(day) for day in days if day in archived.get(symbol, ())}
        with patch.object(sources, "daily_archives", side_effect=daily):
            self.assertFalse(follow._bars_ready(Path("."), ["BTCUSDT", "ETHUSDT", "OLDUSDT"], date(2025, 1, 31)))
            archived["ETHUSDT"].add("2025-01-31")
            # #5874: the import reads ADAUSDT, a reference contract, for the placeholders: waited for too
            self.assertFalse(follow._bars_ready(Path("."), ["BTCUSDT", "ETHUSDT", "OLDUSDT"], date(2025, 1, 31)))
            archived["ADAUSDT"].add("2025-01-31")
            self.assertTrue(follow._bars_ready(Path("."), ["BTCUSDT", "ETHUSDT", "OLDUSDT"], date(2025, 1, 31)))


class KlineFlowTests(unittest.TestCase):
    """What the stored klines lack in kline_flow, filled after everything else of a round, newest month first."""

    def filled(self, memory, answer, clock_=lambda: 0.0, write=None) -> tuple[list, dict]:
        calls, entry = [], {"rows": 0}

        def gather(market, month, cache, symbol, intervals, log):
            calls.append((month, symbol, list(intervals)))
            return SimpleNamespace(report=answer(symbol))
        with patch.object(kline_flow.files, "open_market"), patch.object(kline_flow.time, "monotonic", clock_), \
                patch.object(kline_flow, "due", return_value={"BTCUSDT": ["1h", "1d"], "ETHUSDT": ["1h"]}), \
                patch.object(kline_flow, "gather", side_effect=gather), patch.object(kline_flow, "write", write or (lambda *args: [])):
            follow._round_kline_flow({}, {"bars": {JAN: FEB, FEB: MAR}}, None, Path("."), memory, None, lambda line: None,
                                     {"kline_flow": {"*": entry}}, lambda: None)
        return calls, entry

    def test_the_newest_month_comes_first_and_an_interval_without_a_source_is_not_asked_again(self):
        memory = follow.Memory()
        answer = lambda symbol: {"rows": 5, "quote_outside": 1, "refused": {"1h": "SOURCE_CONFLICT"} if symbol == "BTCUSDT" else {}}  # noqa: E731
        calls, entry = self.filled(memory, answer)
        self.assertEqual(calls, [(month, *rest) for month in (FEB, JAN)
                                 for rest in (("BTCUSDT", ["1h", "1d"]), ("ETHUSDT", ["1h"]))])
        self.assertEqual((entry, memory.skipped), ({"rows": 20, "left": 0, "quote_outside": 4}, {("kline_flow", "BTCUSDT 1h"): [JAN]}))
        calls, _ = self.filled(memory, answer)
        self.assertEqual([rest for _, *rest in calls][::2], [["BTCUSDT", ["1h", "1d"]], ["BTCUSDT", ["1d"]]],
                         "the newest month's later klines still come")

    def test_a_round_stops_starting_contracts_after_its_time_and_a_later_one_goes_on(self):
        ticks = iter([0.0, 1.0, kline_flow.SECONDS, kline_flow.SECONDS, kline_flow.SECONDS])
        calls, entry = self.filled(follow.Memory(), lambda symbol: {"rows": 1, "quote_outside": 0, "refused": {}}, lambda: next(ticks))
        self.assertEqual((len(calls), entry), (1, {"rows": 1, "left": 3, "quote_outside": 0}))

    def test_an_unreachable_source_waits_and_another_failure_stops_the_kind(self):
        def down(symbol):
            raise refusal("SOURCE_UNREACHABLE")

        def full(symbol):
            raise OSError("disk")
        memory = follow.Memory()
        self.assertEqual((self.filled(memory, down)[1]["left"], memory.stopped), (4, {}))
        self.assertEqual((len(self.filled(memory, full)[0]), list(memory.stopped)), (1, [("kline_flow", "*")]))

    def test_a_contract_whose_rows_are_refused_costs_no_other_contract_its_own(self):
        def broken(symbol):
            if symbol == "BTCUSDT":
                raise refusal("CHECK_FAILED")
            return {"rows": 1, "quote_outside": 0, "refused": {}}
        memory = follow.Memory()
        calls, entry = self.filled(memory, broken)
        self.assertEqual((len(calls), entry["rows"], memory.stopped), (4, 2, {}))
        self.assertEqual(memory.skipped, {("kline_flow", f"BTCUSDT {name}"): [JAN] for name in ("1h", "1d")})

    def test_a_month_refused_at_its_write_is_skipped_or_left_never_caught_up(self):
        for code, left, skipped in (("CONCURRENT_IMPORT", 4, []), ("CHECK_FAILED", 2, ["BTCUSDT 1d", "BTCUSDT 1h", "ETHUSDT 1h"])):
            memory = follow.Memory()
            _, entry = self.filled(memory, lambda symbol: {"rows": 1, "quote_outside": 0, "refused": {}},
                                   write=Mock(side_effect=refusal(code)))
            self.assertEqual((entry["rows"], entry["left"], memory.skipped, memory.stopped),
                             (0, left, {("kline_flow", name): [JAN] for name in skipped}, {}))

    def test_a_new_range_ends_the_backfill_at_the_next_contract(self):
        with tempfile.TemporaryDirectory() as name:
            path, memory = Path(name) / "scope.json", follow.Memory()
            path.write_text("one")
            memory.scope_read = path, ranges.stamp(path)

            def answer(symbol):
                path.write_text("another")
                return {"rows": 1, "quote_outside": 0, "refused": {}}
            calls, entry = self.filled(memory, answer)
        self.assertEqual((len(calls), entry["left"]), (1, 3))


class RoundOrderTests(unittest.TestCase):
    """A round with every importer stood in for: what stops what, and the holes once a month."""

    def listing(self, profile, scope) -> dict:
        return {"bars": {JAN: FEB, FEB: MAR, MAR: date(2025, 3, 2)}, "members": {}, "metrics": {"BTCUSDT": days_of(JAN, date(2025, 3, 2))},
                "trades": {"BTCUSDT": {JAN, MAR}}}

    def run_round(self, memory, bars=None, monthly_=None, now=None, klines_=None):
        with patch.object(follow, "_listings", side_effect=self.listing), patch.object(follow, "_behind", return_value={}), \
                patch.object(follow, "_bars", side_effect=bars or (lambda *args: None)), \
                patch.object(follow, "_klines", side_effect=klines_), patch.object(kline_flow, "backfill"), patch.object(follow, "_round_index_klines"), \
                patch.object(follow, "_monthly", side_effect=monthly_ or (lambda *args: None)), \
                patch.object(follow.metrics, "fetched", return_value=(False, False, None)), patch.object(follow, "_holes") as holes:
            status = follow.run_round({}, scope(), Path("."), memory, now or at(date(2025, 3, 2)), lambda _: None)
        return status, holes

    def test_a_kind_refusal_stops_only_its_kind_and_a_market_refusal_everything(self):
        memory = follow.Memory()

        def bars(*args):
            raise refusal("MONTH_EXISTS", "2025-03")
        status, _ = self.run_round(memory, bars=bars)
        kinds = status["kinds"]
        self.assertEqual((kinds["bars"]["scope"]["state"], kinds["bars"]["scope"]["refusal"]["code"],
                          kinds["trades"]["BTCUSDT"]["state"]), ("stopped", "MONTH_EXISTS", "caught_up"))

        def monthly_(*args):
            memory.stopped["*"] = {"code": "DATA_TESTS_FAILED", "message": "a member did not trade on its eve"}
        status, _ = self.run_round(memory, monthly_=monthly_)
        self.assertEqual({entry["state"] for entries_ in status["kinds"].values() for entry in entries_.values()},
                         {"stopped"})

    def test_the_next_round_is_hourly_while_anything_waits_else_the_next_day(self):
        status, _ = self.run_round(follow.Memory())  # everything holds March 1, the last closed day
        self.assertEqual(status["next_round"], "2025-03-03T00:30:00+00:00")
        status, _ = self.run_round(follow.Memory(), now=at(date(2025, 3, 3)))  # March 2 is still to come
        self.assertEqual(status["kinds"]["bars"]["scope"]["state"], "waiting")
        self.assertEqual(status["next_round"], (at(date(2025, 3, 3)) + follow.HOURLY).isoformat())
        now = at(date(2025, 3, 10))  # bars and metrics hold March 1 only: both lagging, nothing waiting
        status, _ = self.run_round(follow.Memory(), now=now)
        self.assertEqual(status["kinds"]["bars"]["scope"]["state"], "lagging")
        self.assertEqual(status["next_round"], (now + follow.HOURLY).isoformat())

    def test_klines_left_since_before_the_lag_are_lagging(self):
        def klines_(profile, listing, cache, memory, log, kinds, spend):
            kinds["1d"] = {"rows": 0, "left": 1, "missing_from": "2025-02-20"}
            kinds["1h"] = {"rows": 0, "left": 1, "missing_from": "2025-03-01"}
        status, _ = self.run_round(follow.Memory(), klines_=klines_)
        self.assertEqual((status["kinds"]["klines"]["1d"]["state"], status["kinds"]["klines"]["1h"]["state"]),
                         ("lagging", "waiting"))

    def test_a_failure_between_imports_is_retried_and_one_about_the_market_stops_everything(self):
        def monthly_(*args):
            raise refusal("MARKET_UNREACHABLE")
        memory = follow.Memory()
        status, _ = self.run_round(memory, monthly_=monthly_)
        self.assertEqual((status["kinds"]["trades"]["BTCUSDT"]["retry"]["code"], memory.stopped),
                         ("MARKET_UNREACHABLE", {}))
        self.assertIsNone(memory.holes_tried, "the holes wait for a round that reads the market, not for next month")

    def test_a_failure_between_imports_that_would_recur_stops_its_kind_and_reads_unhealthy(self):
        """#6982: a corrupt file met outside a contract's own import left its kind waiting, healthy, for ever."""
        for kind, failure, code in (("klines", refusal("CHECK_FAILED"), "CHECK_FAILED"), ("trades", OSError(5, "I/O error"), "OSError")):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                def failing(*args, failure=failure):
                    raise failure
                memory = follow.Memory()
                status, _ = self.run_round(memory, **{{"klines": "klines_", "trades": "monthly_"}[kind]: failing})
                self.assertEqual(list(memory.stopped), [(kind, "*")])
                self.assertEqual({(entry["state"], entry["refusal"]["code"]) for entry in status["kinds"][kind].values()},
                                 {("stopped", code)})
                health.write_status(path := Path(temp) / "status.json", status)
                said: list = []
                self.assertEqual(health.check(path, datetime.fromisoformat(status["at"]), said.append), 1)
                self.assertIn(f"{kind}/", said[0])
        for kind in follow.WHOLE[1:]:  # those a backfill keeps
            with self.subTest(kind=kind):
                memory, kinds = follow.Memory(), {kind: {"*": {"rows": 0}}}
                follow._backfill(kind, memory, kinds, print, Mock(side_effect=refusal("CHECK_FAILED")))
                self.assertEqual(list(memory.stopped), [(kind, "*")])

        def failed(*args):
            raise refusal("DATA_TESTS_FAILED")
        status, _ = self.run_round(memory, monthly_=failed)
        self.assertEqual(memory.stopped["*"]["code"], "DATA_TESTS_FAILED")

    def test_holes_are_tried_in_the_first_round_of_each_month(self):
        memory = follow.Memory()
        _, holes = self.run_round(memory)
        self.assertEqual(holes.call_count, 1)
        _, holes = self.run_round(memory, now=at(date(2025, 3, 20)))
        holes.assert_not_called()
        _, holes = self.run_round(memory, now=at(date(2025, 4, 1)))
        self.assertEqual(holes.call_count, 1)


class CheckTests(unittest.TestCase):
    def test_an_unhealthy_check_prints_why_on_one_line(self):
        now = at(FEB)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "status.json"
            said: list[str] = []
            self.assertEqual(health.check(path, now, said.append), 1)
            health.write_status(path, {"at": (now - timedelta(hours=27)).isoformat(), "kinds": {}})
            self.assertEqual(health.check(path, now, said.append), 1)
            stopped = {"state": "stopped", "refusal": {"code": "MONTH_GAP", "message": "private detail"}}
            health.write_status(path, {"at": now.isoformat(), "kinds": {
                "bars": {"scope": {"state": "caught_up"}},
                "metrics": {"BTCUSDT": {"state": "lagging"}, "ETHUSDT": stopped}}})
            self.assertEqual(health.check(path, now, said.append), 1)
            health.write_status(path, {"at": now.isoformat(), "kinds": {"bars": {"scope": {"state": "unknown"}}}})
            self.assertEqual(health.check(path, now, said.append), 1)
            health.write_status(path, {"at": now.isoformat(), "kinds": {
                "bars": {"scope": {"state": "waiting"}},
                "trades": {"BTCUSDT": {"state": "caught_up", "skipped": ["2025-01"]}}}})
            self.assertEqual(health.check(path, now, said.append), 0)
            self.assertEqual(said, [
                "status unreadable (FileNotFoundError)",
                "status is 27.0 h old",
                "metrics/BTCUSDT lagging; metrics/ETHUSDT stopped (MONTH_GAP)",
                "bars/scope unknown"])

    def test_a_round_in_progress_is_fresh_until_it_has_run_longer_than_stale(self):
        now = at(FEB)
        kinds = {"bars": {"scope": {"state": "caught_up"}}}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "status.json"
            for status, expected, why in (
                    ({"at": (now - timedelta(hours=30)).isoformat(),  # a long daily round, 6 h in
                      "running_since": (now - timedelta(hours=6)).isoformat()}, 0, None),
                    ({"at": (now - timedelta(hours=50)).isoformat(),
                      "running_since": (now - timedelta(hours=27)).isoformat()}, 1,
                     f"a round running since {(now - timedelta(hours=27)).isoformat()} is stuck"),
                    ({"at": (now - timedelta(hours=27)).isoformat()}, 1, "status is 27.0 h old")):  # finished
                health.write_status(path, {**status, "kinds": kinds})
                said: list[str] = []
                with self.subTest(status=status):
                    self.assertEqual(health.check(path, now, said.append), expected)
                    self.assertEqual(said, [] if why is None else [why])


class LoopTests(unittest.TestCase):
    def test_the_first_round_waits_the_start_delay_and_rounds_sleep_in_short_naps(self):
        clock = [at(FEB)]
        naps: list[float] = []
        seen: list[dict] = []

        def sleep(seconds):
            naps.append(seconds)
            clock[0] += timedelta(seconds=seconds)

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "status.json"

            def round_(profile, scoped, cache, memory, now, log):
                seen.append(json.loads(path.read_text()))  # marked running before the round starts
                return {"at": now.isoformat(), "kinds": {}, "next_round": (now + timedelta(hours=1)).isoformat()}

            lines = []
            with patch.object(follow, "round_apart", side_effect=lambda *given: (round_(*given[:6]), given[3])):
                last = follow.follow({}, scope(), Path(temp), path, report=lines.append,
                                     clock=lambda: clock[0], sleep=sleep, rounds=2)
            self.assertEqual(json.loads(path.read_text()), last)
        self.assertEqual(len(lines), 2)
        start = at(FEB) + timedelta(seconds=follow.START_DELAY)
        self.assertEqual(last["at"], (start + timedelta(hours=1)).isoformat())
        self.assertTrue(naps and max(naps) <= follow.NAP and sum(naps) == follow.START_DELAY + 3600)
        self.assertEqual([item["running_since"] for item in seen],
                         [start.isoformat(), (start + timedelta(hours=1)).isoformat()])
        self.assertEqual(seen[0]["at"], start.isoformat())  # the first round has no status before it

    def test_a_restart_keeps_an_unfinished_round_so_a_crash_loop_ages_into_a_stuck_round(self):
        class Killed(BaseException):  # the OOM kill: the process dies inside the round
            pass

        def restart(path: Path, start: datetime) -> None:
            clock = iter([start, start + timedelta(seconds=follow.START_DELAY)])
            with patch.object(follow, "round_apart", side_effect=Killed), self.assertRaises(Killed):
                follow.follow({}, scope(), path.parent, path, clock=lambda: next(clock), sleep=lambda _: None)
            written = (start + timedelta(seconds=follow.START_DELAY)).timestamp()
            os.utime(path, (written, written))

        first, last_round = at(FEB), (at(FEB) - timedelta(hours=1)).isoformat()
        stopped = {"bars": {"scope": {"state": "stopped", "refusal": {"code": "SOURCE_SHAPE"}}}}
        running = (first + timedelta(seconds=follow.START_DELAY)).isoformat()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "status.json"
            health.write_status(path, {"at": last_round, "kinds": stopped})
            start = first
            while start < first + health.STALE + timedelta(hours=1):  # one restart every few minutes
                restart(path, start)
                start += timedelta(seconds=follow.START_DELAY + 38)
            said: list[str] = []
            self.assertEqual(health.check(path, start, said.append), 1)
            self.assertEqual(said, [f"a round running since {running} is stuck"])
            # the kinds are the round's: a restart lifts the stop
            self.assertEqual(json.loads(path.read_text()), {"at": last_round, "running_since": running})
            back = start + health.STALE  # back from an outage longer than STALE: the round starts afresh
            restart(path, back)
            self.assertEqual(json.loads(path.read_text())["running_since"],
                             (back + timedelta(seconds=follow.START_DELAY)).isoformat())
            self.assertEqual(health.check(path, back + timedelta(hours=4), said.append), 0)

    def test_a_round_apart_returns_the_status_and_memory_of_the_round_in_its_own_process(self):
        memory = follow.Memory(skipped={("trades", "BTCUSDT"): [JAN]})
        now = at(date(2025, 3, 2))
        here = follow.run_round({}, scope(), Path("."), follow.Memory(skipped=dict(memory.skipped)), now, print)
        status, kept = follow.round_apart({}, scope(), Path("."), memory, now, print)
        self.assertEqual(status, here)  # a profile with no market directory: the round's refusal, from the child
        self.assertEqual(status["kinds"]["trades"]["BTCUSDT"]["skipped"], ["2025-01"])
        self.assertIsNot(kept, memory)
        self.assertEqual(kept, memory)

    def test_a_stopped_follow_leaves_no_round_importing(self):
        """#5895: a follow stopped or killed mid-round ends its round's process and the round's import workers."""
        script = ("import sys\nfrom market import follow\nfrom tests.market import test_follow\n"
                  "follow._round = test_follow._hold\nfollow.round_apart(sys.argv[1], None, None, None, None, print)\n")
        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGKILL):
            with self.subTest(signal=signum.name), tempfile.TemporaryDirectory() as name:
                pids, started = Path(name) / "pids", []
                process = subprocess.Popen([sys.executable, "-c", script, str(pids)], cwd=Path(__file__).parents[2],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    deadline = time.monotonic() + 60
                    while not (pids.exists() and len(pids.read_text().split()) == 2) and time.monotonic() < deadline:
                        time.sleep(0.1)
                    started = [int(pid) for pid in pids.read_text().split()]
                    process.send_signal(signum)
                    process.wait(10)
                    deadline = time.monotonic() + 10
                    while any(map(_alive, started)) and time.monotonic() < deadline:
                        time.sleep(0.1)
                    self.assertEqual([pid for pid in started if _alive(pid)], [], "the round outlived its follow")
                finally:
                    for pid in [process.pid, *started]:
                        if _alive(pid):
                            os.kill(pid, signal.SIGKILL)
                    process.wait(10)

    def test_an_empty_bar_list_is_refused_at_start(self):
        caught = refused(follow.follow, {}, scope(bar_symbols=[]), Path("."), Path("status.json"), rounds=1)
        self.assertEqual(caught.code, "EMPTY_SYMBOLS")

def _hold(pids, *_):
    """A round that starts an import worker of its own and runs on: its process ID and the worker's go to `pids`."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    from shared import pools
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"), initializer=pools.ends_with_parent) as pool:
        worker = pool.submit(os.getpid).result()
        Path(pids).write_text(f"{os.getpid()} {worker}")
        time.sleep(120)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class RoundTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="follow-test-")
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)
        # A download no stand-in exchange serves fails the test instead of reaching Binance.
        offline = patch.object(sources, "_get", side_effect=AssertionError("network access outside serving()"))
        offline.start()
        self.addCleanup(offline.stop)

    def market(self, symbols=("BTCUSDT", "ETHUSDT")) -> dict:
        """A market holding January 1-30 of each contract."""
        import numpy as np
        profile = directory(self.addCleanup)
        times = START - sources.DAY + np.arange(2880, dtype=np.int64) * 60_000
        price = np.full(2880, 100 * 10**8, dtype=np.int64)
        columns = {"ts_open": times, **{name: price for name in ("open", "high", "low", "close")},
                   "volume": np.full(2880, 10000, dtype=np.int64)}
        seed(profile, month="2025-01", through="2025-02-01",
             terms=[("BTCUSDT", {"price_increment": "0.01", "size_increment": "0.001"})],
             bars={("BTCUSDT", "LAST"): columns, ("BTCUSDT", "MARK"): {**columns, "volume": np.zeros(2880, np.int64)}},
             members=[(JAN, "BTCUSDT")])
        exchange = Exchange(START)
        for symbol in symbols:
            for n in range(1, 31):
                put(exchange, date(2025, 1, n), day_text(date(2025, 1, n), symbol), symbol)
        with serving(exchange):
            metrics.import_month(profile, JAN, self.cache, list(symbols), log=lambda _: None)
        return profile

    @staticmethod
    def raising(code: str):
        raise refusal(code)

    def exchange(self, days: dict[str, list[date]], broken=()) -> Exchange:
        """Sound archives of `days`, but of the `broken` (contract, day), whose files are not metrics."""
        exchange = Exchange(START)
        for symbol, listed in days.items():
            for day in listed:
                text = day_text(day, symbol).replace("create_time", "time" if (symbol, day) in broken else "create_time")
                put(exchange, day, text, symbol)
        return exchange

    def round(self, profile, memory, now, symbols=("BTCUSDT", "ETHUSDT")):
        """A round of metrics only: bars and aggTrades have their own tests with the importers stood in for."""
        with patch.object(follow, "_bars"), patch.object(follow, "_monthly"), patch.object(follow, "_holes"):
            status = follow.run_round(profile, scope(symbols), self.cache, memory, now,
                                      lambda _: None)
        return {**status, "contracts": status["kinds"]["metrics"]}

    def test_no_symbols_keeps_bars_and_only_the_metrics_the_market_already_follows(self):
        with serving(Exchange(START)), patch.object(follow, "_bars") as bars:
            status = follow.run_round(self.market(), scope(()), self.cache, follow.Memory(), at(FEB), lambda _: None)
        bars.assert_called_once()
        self.assertEqual(status["kinds"]["trades"], {})
        self.assertEqual({symbol: entry["missing_from"] for symbol, entry in status["kinds"]["metrics"].items()},
                         {"BTCUSDT": "2025-01-31", "ETHUSDT": "2025-01-31"})

    def test_a_round_drops_the_archives_of_the_days_it_imported(self):
        profile = self.market(("BTCUSDT",))
        key = sources.metrics_key("BTCUSDT", "2025-01-31")
        with serving(self.exchange({"BTCUSDT": [date(2025, 1, 31)]})):
            status = self.round(profile, follow.Memory(), at(FEB), ("BTCUSDT",))
        self.assertEqual(status["contracts"]["BTCUSDT"]["state"], "caught_up")
        self.assertEqual(list((self.cache / sources.UM).rglob("*.zip*")), [])
        self.assertFalse(sources._cached(self.cache, key)[0].exists())

    def test_a_contract_another_import_added_is_kept_current_from_its_last_day(self):
        # ETHUSDT's metrics from Jan 20, added by a manual import; the deployment names only BTCUSDT. Unfollowed, its
        # last day would hold the market's newest day back for ever.
        profile = self.market(("BTCUSDT",))
        with serving(self.exchange({"ETHUSDT": [date(2025, 1, n) for n in range(20, 31)]})):
            metrics.import_month(profile, JAN, self.cache, ["ETHUSDT"], log=lambda _: None, first=date(2025, 1, 20))
        days = {symbol: [date(2025, 1, n) for n in range(1, 32)] for symbol in ("BTCUSDT", "ETHUSDT")}
        with serving(self.exchange(days)):
            status = self.round(profile, follow.Memory(), at(FEB), ("BTCUSDT",))
        self.assertEqual((status["contracts"]["ETHUSDT"]["state"], status["contracts"]["ETHUSDT"]["rows"]),
                         ("caught_up", 288))  # Jan 31 only: nothing before its first day is asked for
        self.assertEqual(files.followed_metrics(files.open_market(profile, "reader")),
                         {"BTCUSDT": date(2025, 1, 31), "ETHUSDT": date(2025, 1, 31)})

    def test_the_metrics_pool_keeps_the_newest_months_members_from_that_month(self):
        # BTCUSDT, January's only member, has no metrics; ETHUSDT's are held through Jan 30 and it is no member.
        profile = self.market(("ETHUSDT",))
        days = {symbol: [date(2025, 1, n) for n in range(1, 32)] for symbol in ("BTCUSDT", "ETHUSDT")}
        with serving(self.exchange(days)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), \
                patch.object(follow, "_holes"):
            kept = follow.run_round(profile, scope((), metrics_pool=True), self.cache, follow.Memory(), at(FEB),
                                    lambda _: None)["kinds"]["metrics"]
            plain = follow.run_round(self.market(("ETHUSDT",)), scope(()), self.cache, follow.Memory(), at(FEB),
                                     lambda _: None)["kinds"]["metrics"]
        self.assertEqual({symbol: (entry["state"], entry["rows"]) for symbol, entry in kept.items()},
                         {"BTCUSDT": ("caught_up", 31 * 288), "ETHUSDT": ("caught_up", 288)})
        self.assertEqual(sorted(plain), ["ETHUSDT"])

    def test_the_pools_first_day_fills_the_earlier_months_last_and_without_it_none(self):
        profile = self.market(("ETHUSDT",))
        seed(profile, month="2025-02", through="2025-02-02", terms=[], bars={}, members=[(JAN, "BTCUSDT"), (FEB, "ETHUSDT")])
        days = {symbol: [*(date(2025, 1, n) for n in range(1, 32)), FEB] for symbol in ("BTCUSDT", "ETHUSDT")}
        for first, rows in ((None, 0), (date(2025, 1, 30), 2 * 288)):
            pool = ranges.scope_of(JAN, [], first, None, metrics_pool=True)
            self.assertEqual(ranges.scope_record(pool)["metrics_from"], first and first.isoformat())
            with serving(self.exchange(days)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), patch.object(follow, "_holes"):
                kinds = follow.run_round(profile, pool, self.cache, follow.Memory(), at(date(2025, 2, 2)), lambda _: None)["kinds"]
            self.assertEqual((kinds["metrics_history"]["*"]["rows"], kinds["metrics_history"]["*"]["state"]), (rows, "caught_up"))
            self.assertEqual((sorted(kinds["metrics"]), kinds["metrics"]["ETHUSDT"]["state"]), (["ETHUSDT"], "caught_up"))
        self.assertIsNone(ranges.scope_of(JAN, [], JAN, None).metrics_from)

    def test_the_pool_keeps_a_contract_not_yet_a_member_from_its_first_traded_day_and_it_holds_nothing_back(self):
        """#6576. NEWUSDT, listed on January 28, is no member; its archive of the 30th is late. GONEUSDT has klines, no volume."""
        profile, memory = self.market(("BTCUSDT",)), follow.Memory()
        seed_klines(profile, "NEWUSDT", [date(2025, 1, n) for n in range(28, 32)])
        seed_klines(profile, "GONEUSDT", sorted(days_of(JAN, FEB)), 0)
        days = {"BTCUSDT": sorted(days_of(JAN, FEB)), "NEWUSDT": [date(2025, 1, 28), date(2025, 1, 29), date(2025, 1, 31)]}
        for today, held, state, unpublished in ((FEB, 2, "waiting", []), (date(2025, 2, 4), 3, "caught_up", ["2025-01-30"])):
            with self.subTest(today=today), serving(self.exchange(days)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), \
                    patch.object(follow, "_holes"), patch.object(follow, "_round_klines"), patch.object(follow, "_round_index_klines"), \
                    patch.object(follow, "_lacking", return_value={}), patch.object(metrics, "datetime", wraps=datetime) as clocked:
                clocked.now.return_value = at(today)
                kept = follow.run_round(profile, scope((), metrics_pool=True), self.cache, memory, at(today), lambda _: None)["kinds"]["metrics"]
            self.assertEqual(sorted(kept), ["BTCUSDT", "NEWUSDT"])
            market = files.open_market(profile, "reader")
            self.assertEqual((len(metrics.held_days(market, "NEWUSDT")), files._metrics_day(market)), (held, date(2025, 1, 31)))
            if today == FEB:
                self.assertEqual((kept["NEWUSDT"]["state"], kept["NEWUSDT"]["missing_from"], kept["NEWUSDT"]["unpublished"]),
                                 (state, "2025-01-30", unpublished))
                # In February's universe it holds back that month's eve, whose market day reads those members, and no day before.
                seed(profile, month="2025-02", through="2025-02-02", terms=[], bars={}, members=[(JAN, "BTCUSDT"), (FEB, "BTCUSDT"), (FEB, "NEWUSDT")])
                self.assertEqual(files._metrics_day(market), date(2025, 1, 30))

    def test_a_replay_of_the_pool_runs_from_before_its_contracts_are_members(self):
        """#6576: BTCUSDT is January's, February's and March's member. NEWUSDT, listed on January 20, and HOLEUSDT, on the 25th and
        without an archive, are March's; the runner starts each two daily klines after its listing."""
        profile, today = directory(self.addCleanup), date(2025, 3, 5)  # February 28 has settled
        listed = {"BTCUSDT": JAN, "NEWUSDT": date(2025, 1, 20), "HOLEUSDT": date(2025, 1, 25)}
        bars = {}
        for symbol, first in listed.items():
            opens = [day_ms(day) for day in sorted(days_of(first, date(2025, 3, 2)))]
            for kind, volume in (("LAST", 10**8), ("MARK", 0)):
                bars[symbol, kind] = {"ts_open": opens, **{name: [100 * 10**8] * len(opens) for name in ("open", "high", "low", "close")},
                                      "volume": [volume] * len(opens)}
            seed_klines(profile, symbol, sorted(days_of(first, date(2025, 3, 2))))
        members = [*((month, "BTCUSDT") for month in (JAN, FEB, MAR)), (MAR, "NEWUSDT"), (MAR, "HOLEUSDT")]
        market_day = seed(profile, month="2025-03", through="2025-03-02", bars=bars, members=members,
                          funding={"BTCUSDT": [(day_ms(month), Decimal("0.0001")) for month in (JAN, FEB, MAR)]},
                          terms=[(symbol, {"price_increment": "0.01", "size_increment": "0.001"}) for symbol in listed])
        exchange = self.exchange({symbol: sorted(days_of(listed[symbol], date(2025, 3, 2))) for symbol in ("BTCUSDT", "NEWUSDT")})
        with serving(exchange), patch.object(follow, "_bars"), patch.object(follow, "_round_klines"), patch.object(follow, "_round_index_klines"), \
                patch.object(follow, "_round_kline_flow"):
            kinds = follow.run_round(profile, ranges.scope_of(JAN, [], JAN, None, metrics_pool=True), self.cache, follow.Memory(), at(today),
                                     lambda _: None)["kinds"]
        self.assertEqual((kinds["metrics_history"]["*"]["state"], kinds["metrics_history"]["*"]["left"]), ("caught_up", 0))
        start, end = day_ms(date(2025, 1, 10)) * 10**6, day_ms(date(2025, 3, 2)) * 10**6
        window = parse_window(*map(utc_text, (start, start, end)))
        source = SimpleNamespace(warmup=(("1-DAY", 2),), funding=0)

        def planned():
            pool = universe.membership_path(files.open_market(profile, "reader"), market_day, end)["membership"]
            done = export.export_catalogs(profile, market_day, sorted(pool), start, end, root=self.cache / "exports", workers=1, tracks=("metrics",))
            return run.plan(load.read_market(Path(done["root"]), sorted(pool), market_day, start, end), window, source, pool, False, ("metrics",))
        inputs, limitations, _, _ = planned()
        self.assertEqual({row["symbol"]: clock.ms_day(given.trade_start_ns // 10**6) for row, given in inputs},
                         {"BTCUSDT": date(2025, 1, 10), "NEWUSDT": date(2025, 1, 22), "HOLEUSDT": date(2025, 1, 27)})
        self.assertIn("HOLEUSDT 34 (2025-01-27 to 2025-03-01)", " ".join(limitations))
        dropped(profile, "metrics", JAN, "NEWUSDT")
        caught = refused(planned, error=RunnerRefusal)
        self.assertEqual((caught.code, "NEWUSDT 2025-01" in str(caught), "HOLEUSDT" in str(caught)), ("METRICS_MISSING", True, False))

    def test_a_month_never_published_is_stored_so_for_a_named_contract_and_once_it_settles(self):
        for symbols, rounds in ((["BTCUSDT"], [date(2025, 2, 10)]), ([], [date(2025, 2, 2), date(2025, 2, 10)])):
            profile, memory = self.market(("ETHUSDT",)), follow.Memory()
            seed(profile, month="2025-02", through="2025-02-02", terms=[], bars={}, members=[(JAN, "BTCUSDT"), (JAN, "ETHUSDT"), (FEB, "ETHUSDT")])
            pool = ranges.scope_of(JAN, symbols, JAN, JAN, metrics_pool=True)
            days = {"ETHUSDT": [*(date(2025, 1, n) for n in range(1, 32)), *(date(2025, 2, n) for n in range(1, 10))]}
            for today in rounds:
                with serving(self.exchange(days)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), patch.object(follow, "_holes"):
                    follow.run_round(profile, pool, self.cache, memory, at(today), lambda _: None)
            stored = metrics.stored_days(files.open_market(profile, "reader"))
            self.assertEqual(stored["BTCUSDT"], {JAN: set()}, symbols)

    def test_each_contract_imports_its_own_days_and_an_unsettled_month_end_holds_the_next_month_back(self):
        profile = self.market()
        # Feb 3: BTCUSDT has Jan 31, Feb 1 and 2; ETHUSDT's Jan 31 is not out, its February days are.
        days = {"BTCUSDT": [date(2025, 1, 31), FEB, date(2025, 2, 2)], "ETHUSDT": [FEB, date(2025, 2, 2)]}
        with serving(self.exchange(days)):
            status = self.round(profile, follow.Memory(), at(date(2025, 2, 3)))
        btc, eth = status["contracts"]["BTCUSDT"], status["contracts"]["ETHUSDT"]
        self.assertEqual((btc["state"], btc["rows"], btc["missing_days"]), ("caught_up", 864, 0))
        # Jan 31 may still be published: February waits, as the days after it in its month would.
        self.assertEqual((eth["state"], eth["rows"], eth["missing_from"]), ("waiting", 0, "2025-01-31"))
        self.assertEqual(status["next_round"], (at(date(2025, 2, 3)) + follow.HOURLY).isoformat())
        stored = read(profile, "metrics")["symbol"].to_pylist()
        self.assertEqual([stored.count(symbol) for symbol in ("BTCUSDT", "ETHUSDT")], [33 * 288, 30 * 288])
        # A day later ETHUSDT's Jan 31, now older than sources.SETTLE_DAYS, is listed and not asked for again, and its
        # February days land; both wait for Feb 3.
        with serving(self.exchange(days)):
            later = self.round(profile, follow.Memory(), at(date(2025, 2, 4)))
        btc, eth = later["contracts"]["BTCUSDT"], later["contracts"]["ETHUSDT"]
        self.assertEqual((btc["state"], btc["rows"], eth["state"], eth["rows"], eth["unpublished"]),
                         ("waiting", 0, "waiting", 576, ["2025-01-31"]))

    def test_a_held_lock_retries_and_a_content_refusal_stops_only_its_contract_until_restart(self):
        profile = self.market()
        days = {"BTCUSDT": [date(2025, 1, 31)], "ETHUSDT": [date(2025, 1, 31)]}
        stopped = follow.Memory()
        with files.lock(files.open_market(profile, "import")), serving(self.exchange(days)):
            status = self.round(profile, stopped, at(FEB))
        self.assertEqual({entry["retry"]["code"] for entry in status["contracts"].values()}, {"CONCURRENT_IMPORT"})
        self.assertEqual({entry["state"] for entry in status["contracts"].values()}, {"waiting"})
        self.assertEqual(stopped.stopped, {})
        self.cache = Path(tempfile.mkdtemp(dir=self.cache))  # the first round cached the sound archives
        original = metrics.gather
        with serving(self.exchange(days)), patch.object(follow.metrics, "gather", side_effect=lambda *a: (
                original(*a) if a[5] == "BTCUSDT" else self.raising("DATA_SHAPE"))):
            status = self.round(profile, stopped, at(FEB, 2))
        self.assertEqual(status["contracts"]["BTCUSDT"]["state"], "caught_up")
        eth = status["contracts"]["ETHUSDT"]
        self.assertEqual((eth["state"], eth["refusal"]["code"]), ("stopped", "DATA_SHAPE"))
        with serving(self.exchange(days)), patch.object(follow.metrics, "import_month") as imported:
            self.assertEqual(self.round(profile, stopped, at(FEB, 3))["contracts"]["ETHUSDT"]["state"], "stopped")
            imported.assert_not_called()

    def test_one_contracts_broken_archives_hold_the_market_for_settle_days_and_a_replay_runs_through_them(self):
        """#6272: a broken file is a missing one. Its contract's month is stored without rows before the market's day enters it."""
        profile, memory = self.market(), follow.Memory()
        self.member(profile, "BTCUSDT", "ETHUSDT")
        jan, feb = date(2025, 1, 31), [date(2025, 2, n) for n in range(1, 8)]
        days = {symbol: [jan, *feb] for symbol in ("BTCUSDT", "ETHUSDT")}
        broken = {("ETHUSDT", day) for day in days["ETHUSDT"]}
        newest = lambda: files._metrics_day(files.open_market(profile, "reader"))  # noqa: E731
        for today, state, head, months in ((date(2025, 2, 3), "waiting", date(2025, 1, 30), [JAN]), (date(2025, 2, 6), "waiting", date(2025, 2, 5), [JAN, FEB])):
            until = {symbol: [day for day in listed if day < today] for symbol, listed in days.items()}
            with serving(self.exchange(until, broken)):
                status = self.round(profile, memory, at(today))
            self.assertEqual((status["contracts"]["ETHUSDT"]["state"], newest(), sorted(metrics.stored_days(files.open_market(profile, "reader"))["ETHUSDT"])),
                             (state, head, months))
        # Sound after all, a later day goes into the file without rows, and the settled ones with it.
        with serving(self.exchange({"ETHUSDT": days["ETHUSDT"][:-2], "BTCUSDT": days["BTCUSDT"][:-2]})):
            self.round(profile, memory, at(date(2025, 2, 6), 2))
        self.assertEqual(metrics.held_days(files.open_market(profile, "reader"), "ETHUSDT", FEB), set(feb[:5]))

    def test_the_market_enters_no_month_a_member_has_no_file_of(self):
        """With no archive at all, or none of the month's first day yet (the days after it wait)."""
        pool = ranges.scope_of(JAN, [], None, None, metrics_pool=True)
        for never, late in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(never=never, late=late):
                profile, memory = self.market(("BTCUSDT",) if never else ("BTCUSDT", "ETHUSDT")), follow.Memory()
                self.member(profile, "BTCUSDT", "ETHUSDT")
                self.cache = Path(tempfile.mkdtemp(dir=self.cache))
                for day in range(2, 7):
                    now = at(date(2025, 2, day))
                    days = {"BTCUSDT": [date(2025, 1, 31), *(date(2025, 2, n) for n in range(1, day))],
                            "ETHUSDT": [date(2025, 2, n) for n in range(2, day)] if late else []}
                    with serving(self.exchange(days)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), \
                            patch.object(follow, "_holes"), patch.object(metrics, "datetime", wraps=datetime) as clocked:
                        clocked.now.return_value = now
                        follow.run_round(profile, pool, self.cache, memory, now, lambda _: None)
                    market = files.open_market(profile, "reader")
                    self.assertIn(files._metrics_day(market).replace(day=1), metrics.stored_days(market)["ETHUSDT"], day)

    def test_archives_nobody_can_use_stay_missing_and_are_reported(self):
        """A changed format is no contract's hole: the market stops at its last sound day and says so."""
        profile, memory = self.market(), follow.Memory()
        days = {symbol: [date(2025, 1, 31), *(date(2025, 2, n) for n in range(1, 9))] for symbol in ("BTCUSDT", "ETHUSDT")}
        for now in (at(date(2025, 2, 9)), at(date(2025, 2, 9), 2)):
            with serving(self.exchange(days, {(symbol, day) for symbol in days for day in days[symbol]})):
                status = self.round(profile, memory, now)
            self.assertEqual({(entry["state"], entry["missing_from"]) for entry in status["contracts"].values()}, {("lagging", "2025-01-31")})
        self.assertEqual((memory.unpublished, files._metrics_day(files.open_market(profile, "reader"))), (set(), date(2025, 1, 30)))
        with serving(self.exchange(days)):  # after the fix, without a restart
            status = self.round(profile, memory, at(date(2025, 2, 9), 3))
        self.assertEqual({entry["state"] for entry in status["contracts"].values()}, {"caught_up"})

    def test_a_contract_that_stopped_trading_is_not_lagging_after_a_restart_and_one_still_trading_is(self):
        """#6548: a restart forgets the days with no archive. ETHUSDT trades on no day after its
        metrics end, though Binance goes on giving its minutes; #6354: BTCUSDT trades on, and SOLUSDT has no bars that say, and both lack the same days."""
        symbols = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
        profile, today = self.market(symbols), date(2025, 2, 9)
        feb = [day_ms(day) for day in sorted(days_of(FEB, today))]
        seed(profile, month="2025-02", through=today.isoformat(), terms=[], members=[(FEB, "BTCUSDT")], bars={
            (symbol, "LAST"): {"ts_open": feb, **{name: [1] * len(feb) for name in ("open", "high", "low", "close")}, "volume": [volume] * len(feb)}
            for symbol, volume in (("BTCUSDT", 1), ("ETHUSDT", 0))})
        path, seen = self.cache / "status.json", []
        with serving(Exchange(START)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), patch.object(follow, "_holes"), \
                patch.object(follow, "_round_metrics", side_effect=lambda *_: seen.append(json.loads(path.read_text())["kinds"]["metrics"])):
            status = follow.run_round(profile, scope(symbols), self.cache, follow.Memory(), at(today), lambda _: None,
                                      (path, {"at": at(today).isoformat(), "running_since": at(today).isoformat()}))
        for metrics_ in (seen[0], status["kinds"]["metrics"]):
            self.assertEqual({symbol: (entry["state"], entry["missing_from"]) for symbol, entry in metrics_.items()},
                             {"BTCUSDT": ("lagging", "2025-01-31"), "ETHUSDT": ("caught_up", None), "SOLUSDT": ("lagging", "2025-01-31")})

    def test_a_delisted_contracts_trades_are_caught_up_and_those_of_one_still_trading_lag(self):
        """#6605 D8: no archive comes after its last trade, so the import stayed unhealthy. BTCUSDT trades on, and SOLUSDT has no
        bars that say."""
        symbols, today = ("BTCUSDT", "ETHUSDT", "SOLUSDT"), date(2025, 3, 9)
        profile, feb = self.market(symbols), [day_ms(day) for day in sorted(days_of(FEB, date(2025, 2, 28)))]
        seed(profile, month="2025-02", through="2025-03-01", terms=[], members=[(FEB, "BTCUSDT")], bars={
            (symbol, "LAST"): {"ts_open": feb, **{name: [1] * len(feb) for name in ("open", "high", "low", "close")}, "volume": [volume] * len(feb)}
            for symbol, volume in (("BTCUSDT", 1), ("ETHUSDT", 0))})
        seed(profile, month="2025-03", through=today.isoformat(), terms=[], bars={("BTCUSDT", "LAST"): {
            "ts_open": [day_ms(day) for day in sorted(days_of(MAR, today))],
            **{name: [1] * 8 for name in ("open", "high", "low", "close", "volume")}}})
        held = {symbol: {JAN} for symbol in symbols}
        jan = {"ts_open": [day_ms(date(2025, 1, 5))], **{name: [1] for name in ("open", "high", "low", "close", "volume")}}
        seed(profile, month="2025-01", through="2025-02-01", terms=[], bars={("ETHUSDT", "LAST"): jan})
        with patch.object(follow, "_held", return_value=held), serving(Exchange(START)):
            # The bar list's ETHUSDT has no March bars, lacked anew with each day March gains (_lacking). A month before it may
            # lack trades of it until an addition has found none.
            for bar_symbols, lacking, state in ((None, {}, "caught_up"), (["BTCUSDT", "ETHUSDT"], {FEB: ["ETHUSDT"]}, "lagging"),
                                                (["BTCUSDT", "ETHUSDT"], {MAR: ["ETHUSDT"]}, "caught_up"), (["BTCUSDT"], {}, "lagging")):
                with patch.object(follow, "_lacking", return_value=lacking):
                    status = self.round_of(profile, scope(symbols, bar_symbols=bar_symbols), today)
                self.assertEqual({symbol: entry["state"] for symbol, entry in status["kinds"]["trades"].items()},
                                 {"BTCUSDT": "lagging", "ETHUSDT": state, "SOLUSDT": "lagging"})
            held["ETHUSDT"] = {date(2024, 12, 1)}  # the month of its last trade is still to come
            status = self.round_of(profile, scope(symbols), today)
            self.assertEqual(status["kinds"]["trades"]["ETHUSDT"]["state"], "lagging")

    def round_of(self, profile: dict, scoped, today: date) -> dict:
        with patch.object(follow, "_bars"), patch.object(follow, "_additions"), patch.object(follow, "_monthly"), \
                patch.object(follow, "_holes"), patch.object(follow, "_round_metrics"), patch.object(follow, "_round_klines"), \
                patch.object(follow, "_backfill"):
            return follow.run_round(profile, scoped, self.cache, follow.Memory(), at(today), lambda _: None)

    def test_metrics_a_round_has_imported_no_longer_read_lagging_while_it_runs(self):
        """#6548: a pool turned on read lagging, contract by contract, for the hours the round then went on."""
        profile, seen = self.market(("BTCUSDT",)), []
        path = self.cache / "status.json"
        wanted = {"BTCUSDT": sorted(days_of(JAN, date(2025, 2, 6)))}
        with serving(self.exchange(wanted)), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), patch.object(follow, "_holes"), \
                patch.object(follow, "_round_index_klines", side_effect=lambda newest, *_, **more: seen.append(
                    json.loads(path.read_text())["kinds"])):
            follow.run_round(profile, scope(("BTCUSDT",)), self.cache, follow.Memory(), at(date(2025, 2, 6)), lambda _: None,
                             (path, {"at": at(FEB).isoformat(), "running_since": at(FEB).isoformat(),
                                     "kinds": {"premium_index": {"*": {"state": "stopped", "missing_from": "2025-01-05", "left": 3, "refusal": {"code": "SOURCE_SHAPE"}}},
                                               "kline_flow": {"*": {"state": "waiting", "left": 2}}}}))
        self.assertEqual([kinds["metrics"]["BTCUSDT"]["state"] for kinds in seen], ["caught_up", "caught_up"])
        self.assertEqual([kinds["kline_flow"]["*"]["state"] for kinds in seen], ["waiting", "caught_up"], "a kind's own pass")
        self.assertEqual({kinds["premium_index"]["*"]["state"] for kinds in seen}, {"lagging"}, "a lag nobody filled stays (#6354)")
        self.assertTrue(all("refusal" not in kinds["premium_index"]["*"] for kinds in seen), "a stop the round does not have")

    def test_kline_flow_no_import_brings_is_lagging_once_the_klines_are_days_ahead_of_it(self):
        """#6776: klines through January 31, their trades and taker buys through January 20, and every import of those fails."""
        profile = self.market(("BTCUSDT",))
        seed_klines(profile, "BTCUSDT", sorted(days_of(JAN, FEB)))

        def flow(through: date) -> None:
            opens = [day_ms(day) for day in sorted(days_of(JAN, through))]
            forged(profile, "kline_flow", JAN, "BTCUSDT", {
                "symbol": ["BTCUSDT"] * len(opens), "interval": ["1d"] * len(opens), "ts_open": opens, "count": [1] * len(opens),
                "quote_volume": [Decimal(1)] * len(opens), "taker_buy_volume": [0] * len(opens),
                "taker_buy_quote_volume": [Decimal(0)] * len(opens)})

        path, seen = self.cache / "status.json", []
        for through in (date(2025, 1, 21), FEB):
            flow(through)
            with patch.object(follow, "_bars"), patch.object(follow, "_monthly"), patch.object(follow, "_holes"), \
                    patch.object(follow, "_round_klines"), patch.object(follow, "_round_metrics"), \
                    patch.object(follow, "_round_index_klines"), \
                    patch.object(kline_flow, "gather", side_effect=refusal("MARKET_UNREACHABLE")):
                status = follow.run_round(profile, scope(()), self.cache, follow.Memory(), at(FEB), lambda _: None)
            entry = status["kinds"]["kline_flow"]["*"]
            path.write_text(json.dumps({**status, "kinds": {"kline_flow": {"*": entry}}}))
            seen.append((entry["state"], entry.get("missing_from"), entry["left"], health.check(path, at(FEB), lambda _: None)))
        self.assertEqual(seen, [("lagging", "2025-01-21", 1, 1), ("caught_up", None, 0, 0)])

    def test_kline_flow_alone_behind_keeps_the_rounds_hourly(self):
        """#6776: as an index series: each round fills an hour of it, so daily rounds would leave it behind for days."""
        profile = self.market(("BTCUSDT",))

        def states(listing, scope, memory, now, kinds):
            for kind, entries in kinds.items():
                for entry in entries.values():
                    entry["state"] = "lagging" if kind == "kline_flow" else "caught_up"

        with patch.object(follow, "_states", states), patch.object(follow, "_bars"), patch.object(follow, "_monthly"), \
                patch.object(follow, "_holes"), patch.object(follow, "_round_klines"), patch.object(follow, "_round_metrics"), \
                patch.object(follow, "_round_index_klines"), patch.object(follow, "_round_kline_flow"):
            status = follow.run_round(profile, scope(()), self.cache, follow.Memory(), at(FEB), lambda _: None)
        self.assertEqual(status["next_round"], (at(FEB) + follow.HOURLY).isoformat())

    def test_an_index_history_waits_only_while_a_backfill_before_it_uses_up_its_hour(self):
        """#6549: after a restart it asks again, for hours, for days no source gives."""
        profile, given = self.market(("BTCUSDT",)), []
        pool = ranges.scope_of(JAN, [], JAN, None, metrics_pool=True)
        seed(profile, month="2025-02", through="2025-02-02", terms=[], bars={}, members=[(JAN, "BTCUSDT"), (JAN, "ETHUSDT"), (FEB, "BTCUSDT")])
        days = {symbol: [*sorted(days_of(JAN, FEB)), FEB] for symbol in ("BTCUSDT", "ETHUSDT")}
        for seconds, broken, left in ((0, (), 1), (3600, {("ETHUSDT", date(2025, 1, 31))}, 1), (3600, (), 0)):
            said: list[str] = []
            with self.subTest(seconds=seconds, broken=broken), serving(self.exchange(days, broken)), patch.object(follow, "_bars"), \
                    patch.object(follow, "_monthly"), patch.object(follow, "_holes"), patch.object(metrics, "SECONDS", seconds), \
                    patch.object(follow, "_round_index_klines", side_effect=lambda newest, *_, **more: given.append((newest, more))):
                kinds = follow.run_round(profile, pool, self.cache, follow.Memory(), at(date(2025, 2, 2)), said.append)["kinds"]
                self.assertEqual(kinds["metrics_history"]["*"]["left"], left)
                history = [line for line in said if line.startswith("metrics history")]
                if not seconds:  # #6547: a month no contract was asked for is not logged as asked for
                    self.assertEqual(history, ["metrics history: 1 contract months left to a later round"])
        self.assertEqual(given, [(True, {}), (False, {"seconds": 0}), *[(True, {}), (False, {})] * 2])

    def test_a_day_binance_never_published_of_anyone_does_not_hold_the_next_month_back(self):
        profile, memory = self.market(("BTCUSDT",)), follow.Memory()
        with serving(self.exchange({"BTCUSDT": [date(2025, 2, n) for n in range(1, 6)]})):
            for hour in (1, 2):
                status = self.round(profile, memory, at(date(2025, 2, 6), hour), ("BTCUSDT",))
        btc = status["contracts"]["BTCUSDT"]
        self.assertEqual((btc["state"], btc["unpublished"], files._metrics_day(files.open_market(profile, "reader"))),
                         ("caught_up", ["2025-01-31"], date(2025, 2, 5)))

    @staticmethod
    def member(profile, *symbols: str) -> None:
        seed(profile, month="2025-02", through="2025-02-02", terms=[], bars={},
             members=[(month, symbol) for month in (JAN, FEB) for symbol in symbols])

    def test_an_unreachable_market_while_importing_is_retried_next_round(self):
        profile = self.market(("BTCUSDT",))
        stopped = follow.Memory()
        lost = refusal("MARKET_UNREACHABLE")
        with serving(self.exchange({"BTCUSDT": [date(2025, 1, 31), FEB]})), patch.object(follow.metrics, "import_month",
                                                                          side_effect=lost) as imported:
            status = self.round(profile, stopped, at(date(2025, 2, 2)), ("BTCUSDT",))
        btc = status["contracts"]["BTCUSDT"]
        self.assertEqual((btc["retry"]["code"], btc["state"], stopped.stopped), ("MARKET_UNREACHABLE", "waiting", {}))
        # January is retried next round: February waits for it, as it would for an unsettled day
        self.assertEqual(imported.call_count, 1)

    def test_a_contract_new_to_the_scope_starts_at_the_first_day_and_an_unreadable_market_waits(self):
        profile = self.market(("BTCUSDT",))
        with serving(self.exchange({"SOLUSDT": [date(2025, 1, 31)]})):
            status = self.round(profile, follow.Memory(), at(FEB), ("BTCUSDT", "SOLUSDT"))
        solana = status["contracts"]["SOLUSDT"]
        self.assertEqual((solana["rows"], solana["unpublished"][0]), (288, "2025-01-01"))
        self.assertEqual(read(profile, "metrics")["symbol"].to_pylist().count("SOLUSDT"), 288)
        gone = {"root": str(Path(profile["root"]) / "missing")}
        status = self.round(gone, follow.Memory(), at(FEB), ("BTCUSDT",))
        self.assertIsNotNone(status["round_refusal"])
        self.assertEqual(status["contracts"]["BTCUSDT"]["state"], "unknown")
        self.assertEqual(status["next_round"], (at(FEB) + follow.HOURLY).isoformat())


class MonthlyImportTests(unittest.TestCase):
    """Quotes and aggTrades through the real importers, from cached archives: the follower's calls agree with the
    files the importers leave."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="follow-monthly-")
        cls.addClassCleanup(cls.temp.cleanup)

    def setUp(self):
        offline = patch.object(sources, "_get", side_effect=AssertionError("network access in a cached test"))
        offline.start()
        self.addCleanup(offline.stop)

    def market(self, gap_on: date | None = None, filled: bool = False):
        """A market holding January's bars and aggTrades of BTCUSDT, and a cache holding every daily
        aggTrades archive from 2024-12-31 through March (a gap on `gap_on`, with that day's raw trades archive, which
        holds the trade the gap lacks when `filled`)."""
        import numpy as np
        name = self._testMethodName.removeprefix("test_")[:40]
        profile = directory(self.addCleanup)
        cache = Path(self.temp.name) / name
        times = START + np.arange(1440, dtype=np.int64) * 60_000
        price = np.full(1440, 100 * 10**8, dtype=np.int64)
        columns = {"ts_open": times, **{key: price for key in ("open", "high", "low", "close")},
                   "volume": np.full(1440, 10000, dtype=np.int64)}
        seed(profile, month="2025-01", through="2025-02-01",
             terms=[("BTCUSDT", {"price_increment": "0.01", "size_increment": "0.001"})],
             bars={("BTCUSDT", "LAST"): columns, ("BTCUSDT", "MARK"): {**columns, "volume": np.zeros(1440, np.int64)}})
        identity = 1
        for moment in range(START - sources.DAY, day_ms(APR), sources.DAY):
            day = datetime.fromtimestamp(moment / 1000, UTC).date()
            rows = two_sided_trades(moment, moment + 3 * 60_000, identity)  # six trades a day, ids contiguous
            identity += len(rows)
            if day == gap_on:
                raw_archive(cache, day.isoformat(), [(row[0], row[1], row[2], row[5], row[6]) for row in rows
                                                     if filled or row is not rows[3]])
                rows = rows[:3] + rows[4:]
            archive(cache, day.isoformat(), rows)
        tradeimport.import_month(profile, JAN, cache, ["BTCUSDT"], log=lambda _: None)
        return profile, cache

    def test_each_closed_month_after_the_latest_is_imported_once_by_the_real_importer(self):
        profile, cache = self.market()
        memory = follow.Memory()
        found, again = entries("BTCUSDT"), entries("BTCUSDT")
        follow._monthly(profile, JAN, ["BTCUSDT"], cache, memory, date(2025, 3, 31), lambda _: None, found)
        self.assertGreater(found["BTCUSDT"]["rows"], 0)
        self.assertEqual(follow._held(profile, ["BTCUSDT"]), {"BTCUSDT": {JAN, FEB}})
        # Nothing more until March closes: no call, so no lock.
        follow._monthly(profile, JAN, ["BTCUSDT"], cache, memory, date(2025, 3, 31), lambda _: None, again)
        self.assertEqual(again["BTCUSDT"]["rows"], 0)
        self.assertEqual(memory.stopped, {})
        self.assertEqual(list(Path(profile["root"]).rglob(".*")), [])

    def test_a_month_with_a_sequence_gap_is_skipped_and_the_next_one_imported(self):
        profile, cache = self.market(gap_on=date(2025, 2, 10))
        memory = follow.Memory()
        with patch.object(tradeimport, "clear"):  # the archive comes again with the same gap
            follow._monthly(profile, JAN, ["BTCUSDT"], cache, memory, APR, lambda _: None, entries("BTCUSDT"))
        self.assertEqual((memory.skipped, memory.stopped), ({("trades", "BTCUSDT"): [FEB]}, {}))
        held = follow._held(profile, ["BTCUSDT"])["BTCUSDT"]
        self.assertEqual(held, {JAN, MAR})
        self.assertEqual(follow.holes(held, JAN), [FEB])
        # Read through outside the lock, the gap month is unsound and the month after it sound.
        self.assertEqual((tradeimport.sound(profile, cache, "BTCUSDT", FEB, True), tradeimport.sound(profile, cache, "BTCUSDT", MAR, True)),
                         (False, True))

    def test_a_month_whose_gap_the_raw_trades_fill_is_imported_with_its_fill(self):
        profile, cache = self.market(gap_on=date(2025, 2, 10), filled=True)
        memory = follow.Memory()
        self.assertTrue(tradeimport.sound(profile, cache, "BTCUSDT", FEB, True))
        follow._monthly(profile, JAN, ["BTCUSDT"], cache, memory, APR, lambda _: None, entries("BTCUSDT"))
        self.assertEqual((memory.skipped, memory.stopped), ({}, {}))
        self.assertEqual(follow._held(profile, ["BTCUSDT"])["BTCUSDT"], {JAN, FEB, MAR})
        self.assertEqual(len(read(profile, "agg_trade_fill")), 1)


class ScopeFileTests(unittest.TestCase):
    """market follow with --scope-file: the MCP service's market_follow tool sets the range there."""

    def test_a_scope_record_reads_back_as_its_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "scope.json"
            for kept in (ranges.scope_of(JAN, [], None, None), ranges.scope_of(JAN, ["BTCUSDT"], date(2025, 1, 15), FEB, ["ETHUSDT"],
                                                                               True)):
                path.write_text(json.dumps(ranges.scope_record(kept)))
                self.assertEqual(ranges.read_scope(path), kept)
            for bad in ({}, {**ranges.scope_record(scope()), "extra": 1},
                        {**ranges.scope_record(scope()), "symbols": ["BTCUSDT", "BTCUSDT"]}):
                path.write_text(json.dumps(bad))
                self.assertRaises(Refusal, ranges.read_scope, path)

    def test_without_a_scope_it_waits_healthy_until_the_file_comes_then_follows_it(self):
        clock = [at(FEB)]
        with tempfile.TemporaryDirectory() as temp:
            status, scope_path = Path(temp) / "status.json", Path(temp) / "scope.json"
            given, checks = [], []

            def sleep(seconds):
                clock[0] += timedelta(seconds=seconds)
                checks.append(health.check(status, clock[0], list().append))
                if clock[0] >= at(FEB, 2) and not scope_path.exists():
                    scope_path.write_text(json.dumps(ranges.scope_record(scope())))

            def round_(profile, scoped, cache, memory, now):
                given.append((scoped, now))
                return {"at": now.isoformat(), "kinds": {}, "next_round": (now + timedelta(hours=1)).isoformat()}

            with patch.object(follow, "round_apart", side_effect=lambda *a: (round_(*a[:5]), a[3])):
                last = follow.follow({}, None, Path(temp), status, scope_file=scope_path, report=list().append,
                                     clock=lambda: clock[0], sleep=sleep, rounds=1)
        self.assertEqual(set(checks), {0})  # healthy while it waits
        self.assertEqual([item for item, _ in given], [scope()])
        self.assertLess(given[0][1] - at(FEB, 2), timedelta(seconds=ranges.SCOPE_POLL + 1))
        self.assertEqual(last["scope"], ranges.scope_record(scope()))
        self.assertNotIn("waiting_for", last)

    def test_a_changed_scope_starts_a_round_at_once_and_a_bad_one_keeps_the_last(self):
        clock = [at(FEB)]
        wider = ranges.scope_of(JAN, ["BTCUSDT", "ETHUSDT"], JAN, JAN)
        with tempfile.TemporaryDirectory() as temp:
            status, scope_path = Path(temp) / "status.json", Path(temp) / "scope.json"
            scope_path.write_text(json.dumps(ranges.scope_record(scope())))
            given, said = [], []

            def sleep(seconds):
                clock[0] += timedelta(seconds=seconds)
                if len(given) == 1 and clock[0] >= at(FEB, 3) and "wider" not in said:
                    said.append("wider")
                    scope_path.write_text(json.dumps(ranges.scope_record(wider)))
                elif len(given) == 2 and "bad" not in said:
                    said.append("bad")
                    scope_path.write_text("{")

            def round_(profile, scoped, cache, memory, now):
                given.append((scoped, now))
                return {"at": now.isoformat(), "kinds": {}, "next_round": (now + timedelta(days=1)).isoformat()}

            with patch.object(follow, "round_apart", side_effect=lambda *a: (round_(*a[:5]), a[3])):
                last = follow.follow({}, None, Path(temp), status, scope_file=scope_path, report=list().append,
                                     clock=lambda: clock[0], sleep=sleep, rounds=3)
            unhealthy = []
            self.assertEqual(health.check(status, clock[0], unhealthy.append), 1)
        self.assertEqual([item for item, _ in given], [scope(), wider, wider])
        self.assertLess(given[1][1] - at(FEB, 3), timedelta(seconds=ranges.SCOPE_POLL + 1))  # not a day later
        self.assertEqual(last["scope_refusal"]["code"], "USAGE_ERROR")
        self.assertEqual(unhealthy, ["the scope file is unreadable (USAGE_ERROR)"])


    def test_a_range_file_mended_while_waiting_is_not_called_unreadable_in_the_round_it_starts(self):
        clock = [at(FEB)]
        with tempfile.TemporaryDirectory() as temp:
            status, scope_path = Path(temp) / "status.json", Path(temp) / "scope.json"
            scope_path.write_text("{")
            running = []

            def sleep(seconds):
                clock[0] += timedelta(seconds=seconds)
                if clock[0] >= at(FEB, 2) and not running:
                    self.assertEqual(json.loads(status.read_text())["scope_refusal"]["code"], "USAGE_ERROR")
                    scope_path.write_text(json.dumps(ranges.scope_record(scope())))

            def round_(profile, scoped, cache, memory, now):
                running.append(json.loads(status.read_text()))
                return {"at": now.isoformat(), "kinds": {}, "next_round": (now + timedelta(hours=1)).isoformat()}

            with patch.object(follow, "round_apart", side_effect=lambda *a: (round_(*a[:5]), a[3])):
                follow.follow({}, None, Path(temp), status, scope_file=scope_path, report=list().append,
                              clock=lambda: clock[0], sleep=sleep, rounds=1)
        self.assertIn("running_since", running[0])
        self.assertNotIn("scope_refusal", running[0], "the round running on the mended file says nothing is wrong")

    def test_a_file_whose_inode_alone_was_renumbered_is_no_change(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "scope.json"
            path.write_text(json.dumps(ranges.scope_record(scope())))
            file, real = ranges.ScopeFile(path, None), Path.stat

            def renumbered(path, *args, **kwargs):  # as Docker Desktop's bind mounts do (#5337)
                found = real(path, *args, **kwargs)
                return SimpleNamespace(st_ino=found.st_ino + 1, st_ctime_ns=found.st_ctime_ns,
                                       st_mtime_ns=found.st_mtime_ns, st_size=found.st_size)
            with patch.object(Path, "stat", renumbered):
                self.assertFalse(file.changed())
                self.assertFalse(follow.Memory(scope_read=(path, file.seen)).superseded())
            os.utime(path)
            self.assertTrue(file.changed())


class LongRoundScopeTests(unittest.TestCase):
    def test_a_range_written_during_a_round_longer_than_its_next_round_starts_the_next(self):
        clock = [at(FEB)]
        wider = ranges.scope_of(JAN, ["BTCUSDT", "ETHUSDT"], JAN, JAN)
        with tempfile.TemporaryDirectory() as temp:
            status, scope_path = Path(temp) / "status.json", Path(temp) / "scope.json"
            scope_path.write_text(json.dumps(ranges.scope_record(scope())))
            given = []

            def round_(profile, scoped, cache, memory, now):
                given.append(scoped)
                if len(given) == 1:  # a first import: hours, past its hourly next_round
                    scope_path.write_text(json.dumps(ranges.scope_record(wider)))
                    clock[0] = now + timedelta(hours=5)
                return {"at": now.isoformat(), "kinds": {}, "next_round": (now + timedelta(hours=1)).isoformat()}

            def sleep(seconds):
                clock[0] += timedelta(seconds=seconds)

            with patch.object(follow, "round_apart", side_effect=lambda *a: (round_(*a[:5]), a[3])):
                last = follow.follow({}, None, Path(temp), status, scope_file=scope_path, report=list().append,
                                     clock=lambda: clock[0], sleep=sleep, rounds=2)
        self.assertEqual(given, [scope(), wider])
        self.assertGreaterEqual(datetime.fromisoformat(last["at"]), at(FEB) + timedelta(hours=5))
