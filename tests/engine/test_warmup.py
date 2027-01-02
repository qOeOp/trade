"""The WARMUP declaration and the replay's warm-up (docs/plans/r1-runtime-contract-20261110.zh.md, 3 and 5): each
declared history arrives once, adjacent, before on_start; no order goes out before it; the first aggregated bar is
complete; an instance waits for its history or, without one, the replay is refused. A declared funding history is the
last settlements before T, the same native updates in replay (the export) and in Paper and Live (Binance's REST)."""

import concurrent.futures
import contextlib
import functools
import hashlib
import io
import json
import tempfile
import time
import unittest
from unittest import mock
import urllib.parse
from pathlib import Path

import numpy as np
from nautilus_trader.model import Bar, BarType, InstrumentId, NautilusDataType, Price, Quantity
from nautilus_trader.persistence import ParquetDataCatalog

from decimal import Decimal

from engine import flow, history, klines, run, strategy, warmup, warmup_log, warmup_read, warmup_venue
from market import writers
from engine.config import Refusal, parse_window, utc_text
from engine.load import load_strategy, read_market
from tests.engine.test_stream import DAY, DAYS, END, MIN, START, contract
from tests.engine.helpers import READ_WAIT_S
from tests.helpers import refused
from shared.clock import utc_ns

NS = 10**6  # per millisecond
WARMED = '''
from decimal import Decimal
from nautilus_trader.model import BarType, OrderSide
from nautilus_trader.trading import Strategy


class Warmed(Strategy):
    """Records each history and bar it receives and when its on_start runs; subscribes to every declared period."""

    WARMUP = DECLARED

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.seen = instrument_id, []

    def on_historical_bars(self, bars):
        self.seen.append(("history", str(bars[0].bar_type), [bar.ts_event for bar in bars], self.clock.timestamp_ns()))
        if ORDER_IN_HISTORY:
            instrument = self.cache.instrument(self.iid)
            self.submit_order(self.order_factory.limit(self.iid, OrderSide.BUY, instrument.make_qty(Decimal("0.001")),
                                                       bars[-1].close))

    def on_historical_funding_rates(self, updates):
        self.seen.append(("funding history", [update.to_dict() for update in updates], self.clock.timestamp_ns()))

    def on_funding_rate(self, update):
        self.seen.append(("funding", update.to_dict()))

    def on_start(self):
        self.seen.append(("start", self.clock.timestamp_ns()))
        if "FUNDING" in self.WARMUP:
            self.subscribe_funding_rates(self.iid)
        for period in (period for period in self.WARMUP if period != "FUNDING"):
            self.subscribe_bars(BarType.from_str(f"{self.iid}-{period}-LAST-EXTERNAL"))
        ON_START

    def on_bar(self, bar):
        self.seen.append(("bar", str(bar.bar_type), bar.ts_event, str(bar.open), str(bar.high), str(bar.low),
                          str(bar.close), str(bar.volume)))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


def source(root: Path, declared: dict, order_in_history=False, on_start="pass"):
    path = root / f"warmed_{hashlib.sha256(repr((declared, order_in_history, on_start)).encode()).hexdigest()[:8]}.py"
    path.write_text(WARMED.replace("DECLARED", repr(declared)).replace("ORDER_IN_HISTORY", str(order_in_history))
                    .replace("ON_START", on_start))
    return load_strategy(path, "Warmed", hashlib.sha256(path.read_bytes()).hexdigest())


def minutes(row) -> list[Bar]:
    return sorted(ParquetDataCatalog(str(row["catalog_path"])).query_bars(
        [f"{row['instrument_id']}-1-MINUTE-LAST-EXTERNAL"]), key=lambda bar: bar.ts_event)


def aggregate(minutes: list[Bar], period: str, instrument_id, start_ns: int) -> list[Bar]:
    """Test oracle: the `period` bars of the complete buckets that open at or after `start_ns` among one-minute bars (ascending,
    each stamped 1 ms before its minute ends), by the market's daily rule (market.series.derive_bars): open is the
    first traded minute's open, high and low are over traded minutes (all minutes when none traded), close is the
    last minute's close, volume is the sum; a bucket without minutes has no bar. A bucket is complete once a later
    minute exists."""
    step, kind = warmup.period_ns(period), warmup.bar_type(instrument_id, period)
    groups: dict[int, list[Bar]] = {}
    for minute in minutes:
        bucket = (minute.ts_event + warmup.MILLISECOND_NS - warmup.MINUTE_NS) // step * step
        if bucket >= start_ns:
            groups.setdefault(bucket, []).append(minute)
    last = max(groups, default=None)
    found = []
    for opened, members in sorted(groups.items()):
        if opened == last:
            break  # not known to be complete
        traded = [bar for bar in members if bar.volume.as_decimal() > 0] or members
        volume = sum((bar.volume.as_decimal() for bar in members), Decimal(0))
        stamp = opened + step - warmup.MILLISECOND_NS
        high = max(traded, key=lambda bar: bar.high.as_decimal()).high
        low = min(traded, key=lambda bar: bar.low.as_decimal()).low
        size = Quantity.from_str(f"{volume:.{members[0].volume.precision}f}")
        found.append(Bar(kind, traded[0].open, high, low, members[-1].close, size, stamp, stamp))
    return found


class DeclarationTests(unittest.TestCase):
    def test_a_declaration_maps_kline_periods_to_whole_numbers_of_bars(self):
        class Valid:
            WARMUP = {"1-DAY": 3, "15-MINUTE": 0, "1-MINUTE": 60}

        class Funded:
            WARMUP = {"FUNDING": 9, "1-DAY": 3}

        self.assertEqual(warmup.declared(Valid), (("1-MINUTE", 60), ("15-MINUTE", 0), ("1-DAY", 3)))
        self.assertEqual(warmup.declared(object), ())
        self.assertEqual((warmup.declared(Funded), warmup.declared_funding(Funded), warmup.declared_funding(Valid)),
                         ((("1-DAY", 3),), 9, 0))
        for value in ({"2-DAY": 1}, {"1-WEEK": 1}, {"15-MINUTE": -1}, {"15-MINUTE": 1.0}, {"15-MINUTE": True},
                      {"1-DAY": "3"}, ["1-DAY"], True, {"FUNDING": -1}, {"FUNDING": "9"}, {"funding": 9}):
            with self.subTest(value=value):
                self.assertEqual(refused(warmup.declared, type("Invalid", (), {"WARMUP": value}),
                                         error=Refusal).code, "WARMUP_INVALID")

    def test_a_start_waits_for_adjacent_histories(self):
        quarter = 15 * 60_000 * NS
        stamps = {"15-MINUTE": [index * quarter - NS for index in (1, 2, 3, 5, 6)]}
        self.assertTrue(warmup.adjacent(stamps["15-MINUTE"], 3 * quarter + 7 * 60_000 * NS, "15-MINUTE", 3))
        self.assertFalse(warmup.adjacent(stamps["15-MINUTE"], 4 * quarter, "15-MINUTE", 4))
        self.assertFalse(warmup.adjacent(stamps["15-MINUTE"], 5 * quarter, "15-MINUTE", 2))  # bucket 4 is missing
        self.assertEqual(warmup.first_start(stamps, (("15-MINUTE", 2),), quarter, 10 * quarter), 2 * quarter)
        self.assertEqual(warmup.first_start(stamps, (("15-MINUTE", 2),), 4 * quarter, 10 * quarter), 6 * quarter)
        self.assertIsNone(warmup.first_start(stamps, (("15-MINUTE", 3),), 4 * quarter, 10 * quarter))
        self.assertEqual(warmup.first_start(stamps, (("15-MINUTE", 0),), quarter + 1, 10 * quarter),
                         quarter + 60_000 * NS)


class UntradedTests(unittest.TestCase):
    def test_a_month_inside_the_window_is_untraded_by_its_own_minutes_alone(self):
        """December 2025 without volume, in a window up to January 3 of a market day that holds more of January (#6601)."""
        december, january, end = (utc_ns(f"{text}T00:00:00Z") for text in ("2025-12-01", "2026-01-01", "2026-01-03"))
        stamps = np.arange(december - DAY * 10**6, end, 60 * 10**9) + 60 * 10**9 - warmup.MILLISECOND_NS
        volumes = np.where((stamps < december) | (stamps >= january), 1.0, 0.0)
        row = {"receipt": {"end_ns": end, "coverage": {"member_months": ["2026-01-01"], "listing_delisting": {
            "data_bounds_proxy": {"last": {"last_open_ms": end // 10**6}}}}}}
        with mock.patch.object(warmup, "bar_volumes", return_value=(stamps, volumes, 3)):
            self.assertEqual([warmup.untraded(row, month) for month in ("2025-11", "2025-12", "2026-01")], [False, True, False])


class FundingTests(unittest.TestCase):
    """Settlement times carry Binance's millisecond jitter (2025-10-02T08:00:00.013Z in the archive and REST)."""
    ROWS = [(1_759_363_200_000, "0.00007784"), (1_759_392_000_013, "0.00010000"), (1_759_420_800_000, "-0.00002100"),
            (1_759_449_600_000, "0E-10")]

    def test_the_history_is_the_updates_the_replay_streams(self):
        with tempfile.TemporaryDirectory() as root:
            writers.write_funding(Path(root), IID, [(at, Decimal(rate)) for at, rate in self.ROWS])
            streamed = ParquetDataCatalog(root).query(NautilusDataType.FundingRateUpdate, identifiers=[IID])
        built = [warmup.funding_update(IID, at * NS, rate) for at, rate in self.ROWS]
        self.assertEqual([update.to_dict() for update in built], [update.to_dict() for update in streamed])
        self.assertEqual([str(update.rate) for update in built], ["0.00007784", "0.0001", "-0.000021", "0"])

    def test_the_history_is_the_last_settlements_before_t_and_a_start_waits_for_them(self):
        updates = [warmup.funding_update(IID, at * NS, rate) for at, rate in self.ROWS]
        at = 1_759_392_000_000 * NS  # the hour of the jittered settlement, which is after it
        self.assertEqual([update.ts_event for update in warmup.funding_history(updates, at, 2)],
                         [1_759_363_200_000 * NS])
        self.assertEqual(warmup.funding_history(updates, at + 60_000 * NS, 2), updates[:2])
        self.assertEqual(warmup.funding_history(updates, 1_759_363_200_000 * NS, 2), updates[:1])  # known at T
        stamps = [update.ts_event for update in updates]
        self.assertEqual(warmup.funding_start(stamps, 2), 1_759_392_060_000 * NS)
        self.assertEqual(warmup.funding_start(stamps, 1), 1_759_363_200_000 * NS)
        self.assertEqual(warmup.funding_start(stamps, 0), 0)
        self.assertIsNone(warmup.funding_start(stamps, 5))

    def test_binance_answers_the_last_settlements_before_t_page_by_page(self):
        hour = 3_600_000
        times = [1_759_276_800_000 + index * 8 * hour + (13 if index % 5 == 0 else 0) for index in range(2500)]
        asked = []

        def get(url, proxy_url):
            if url.endswith("/fapi/v1/fundingInfo"):
                return [{"symbol": "AAAUSDT", "fundingIntervalHours": 8}]
            asked.append(url)
            return [{"symbol": "AAAUSDT", "fundingTime": at, "fundingRate": "0.00010000", "markPrice": "1"}
                    for at in funding_page(url, times)]
        hour = (times[2400] - 13) * NS  # its settlement is 13 ms later: known only at the next minute
        found = klines.settlements(IID, hour, 1500, None, get)
        self.assertEqual([update.ts_event for update in found], [stamp * NS for stamp in times[900:2400]])
        self.assertIn("endTime=" + str(hour // NS), asked[0])
        at = hour + 60_000 * NS
        found = klines.settlements(IID, at, 1500, None, get)
        self.assertEqual([update.ts_event for update in found], [stamp * NS for stamp in times[901:2401]])
        self.assertEqual(len(asked), 16)  # 200 rows each (#7029)
        self.assertEqual(len(klines.settlements(IID, times[3] * NS, 10, None, get)), 4)
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(warmup_read.fetch(IID, at, (), (2, 3), Path(root), None, get, funding=9),
                             ([], found[-9:], []))
            self.assertEqual(refused(warmup_read.fetch, IID, times[3] * NS, (), (2, 3), Path(root), None, get,
                                     funding=9, error=Refusal).code, "WARMUP_INSUFFICIENT")


    def test_a_pool_reads_every_contracts_settlements_once_and_later_only_the_tail(self):
        hour = 3_600_000
        base = 1_759_276_800_000
        held = {"AAAUSDT": [base + index * 8 * hour for index in range(4)],
                "BBBUSDT": [base + index * hour for index in range(30)]}
        asked = []

        def get(url, proxy_url):
            if url.endswith("/fapi/v1/fundingInfo"):
                return [{"symbol": "AAAUSDT", "fundingIntervalHours": 8}, {"symbol": "BBBUSDT", "fundingIntervalHours": 1}]
            asked.append(dict(urllib.parse.parse_qsl(url.split("?")[1])))
            return sorted(({"symbol": symbol, "fundingTime": at, "fundingRate": "0.0001"}
                           for symbol, times in held.items() for at in funding_page(url, times)),
                          key=lambda row: row["fundingTime"])
        self.addCleanup(history.clear)
        at = (base + 24 * hour + 30 * 60_000) * NS
        for symbol in ("AAAUSDT", "BBBUSDT"):
            known, _ = warmup_read.settlements(f"{symbol}-PERP.BINANCE", at, 3, None, get)
            self.assertEqual([update.ts_event // NS for update in known], held[symbol][-3:] if symbol == "AAAUSDT"
                             else [base + 22 * hour, base + 23 * hour, base + 24 * hour])
        self.assertEqual(len(asked), 1)  # both contracts from one read, no symbol named
        self.assertNotIn("symbol", asked[0])
        later = at + 5 * hour * NS
        known, _ = warmup_read.settlements("BBBUSDT-PERP.BINANCE", later, 3, None, get)
        self.assertEqual([update.ts_event // NS for update in known], [base + 27 * hour, base + 28 * hour, base + 29 * hour])
        self.assertEqual(asked[1]["startTime"], str(base + 23 * hour))  # the tail, from an hour before the newest held

    def test_few_contracts_read_a_long_funding_history_each_and_one_that_failed_is_read_again(self):
        """#7029: a page for all contracts draws on a fifth of the budget, so 90 settlements of two contracts take two small reads."""
        hour = 3_600_000
        base = 1_759_276_800_000
        held = {"AAAUSDT": [base + index * 8 * hour for index in range(100)],
                "BBBUSDT": [base + index * 4 * hour for index in range(200)],
                "CCCUSDT": [base + index * hour for index in range(801)]}
        asked, failing = [], {"BBBUSDT"}

        def get(url, proxy_url):
            if url.endswith("/fapi/v1/fundingInfo"):
                return [{"symbol": "AAAUSDT", "fundingIntervalHours": 8}, {"symbol": "BBBUSDT", "fundingIntervalHours": 4}]
            query = dict(urllib.parse.parse_qsl(url.split("?")[1]))
            asked.append((query.get("symbol"), int(query["limit"])))
            if query.get("symbol") in failing:
                raise OSError("unreachable")
            return sorted(({"symbol": symbol, "fundingTime": at, "fundingRate": "0.0001"} for symbol, times in held.items()
                           if query.get("symbol", symbol) == symbol for at in funding_page(url, times)),
                          key=lambda row: row["fundingTime"])[:int(query["limit"])]
        self.addCleanup(history.clear)
        now = (base + 798 * hour + 30 * 60_000) * NS
        names = ("AAAUSDT-PERP.BINANCE", "BBBUSDT-PERP.BINANCE")
        failing.add("AAAUSDT")  # every contract's read fails: T reads each
        warmup_read.preread(names, (), 90, now, None, get)
        self.assertEqual(warmup_read.TABLE.owed, 3)
        history.clear(), failing.remove("AAAUSDT"), asked.clear()
        summary = warmup_read.preread(names, (), 90, now, None, get)
        self.assertEqual((summary["reads"], summary["failed"], warmup_read.TABLE.owed), (3, 1, 2))  # fundingInfo and B at T
        self.assertEqual(sorted(asked), [("AAAUSDT", 200), ("BBBUSDT", 200)])
        asked.clear(), failing.clear()
        for name, symbol in zip(names, ("AAAUSDT", "BBBUSDT"), strict=True):
            known, _ = warmup_read.settlements(name, now + 2 * 60_000 * NS, 90, None, get)
            self.assertEqual([update.ts_event // NS for update in known], [at for at in held[symbol] if at * NS <= now][-90:])
        # B's own history now, then one read for all of what came since the pre-read: a T within no settlement's minute asks no more.
        self.assertEqual(sorted(asked, key=str), [("BBBUSDT", 200), (None, 1000)])
        with mock.patch.object(warmup_read.time, "time_ns", lambda: now + 30 * 60 * 10**9):
            warmup_read.settlements(names[0], now + 2 * 60_000 * NS, 90, None, get)
        self.assertEqual(len(asked), 2)

    def test_a_settlement_published_late_is_read_again_for_a_t_a_minute_after_its_hour(self):
        hour, base, clock, asked = 3_600_000, 1_759_276_800_000, [0], []
        times = [base + index * 8 * hour for index in range(5)]
        at = times[4] * NS + 60 * 10**9

        def get(url, proxy_url):
            if url.endswith("/fapi/v1/fundingInfo"):
                return [{"symbol": "AAAUSDT", "fundingIntervalHours": 8}]
            asked.append("symbol=" in url)
            shown = times if clock[0] >= at + 25 * 10**9 else times[:4]  # 85 s after the hour
            return [{"symbol": "AAAUSDT", "fundingTime": stamp, "fundingRate": "0.0001"} for stamp in funding_page(url, shown)]
        self.addCleanup(history.clear)
        with mock.patch.object(warmup_read.time, "time_ns", lambda: clock[0]):
            clock[0] = at + 15 * 10**9
            with self.assertRaises(warmup_read.FundingPending):
                warmup_read.settlements(IID, at, 3, None, get)
            clock[0] = at + 26 * 10**9
            self.assertEqual([update.ts_event for update in warmup_read.settlements(IID, at, 3, None, get)[0]],
                             [stamp * NS for stamp in times[2:]])
            # With fewer in the table's window than asked, the contract's own history is read once for all the retries.
            history.clear(), asked.clear()
            for second in (15, 17, 19, 26):
                clock[0] = at + second * 10**9
                with contextlib.suppress(warmup_read.FundingPending):
                    found = warmup_read.settlements(IID, at, 5, None, get)[0]
            self.assertEqual([update.ts_event for update in found], [stamp * NS for stamp in times])
            self.assertEqual(asked.count(True), 1)
            history.clear()
            self.assertEqual((warmup_read.TABLE.older, warmup_read.TABLE.owed), ({}, 1))

    def test_a_start_at_a_settlement_hour_waits_until_binance_publishes_it(self):
        hour = 3_600_000

        def binance_funding(times, interval_hours=8):
            def get(url, proxy_url):
                if url.endswith("/fapi/v1/fundingInfo"):
                    return [{"symbol": "AAAUSDT", "fundingIntervalHours": interval_hours}]
                return [{"symbol": "AAAUSDT", "fundingTime": at, "fundingRate": "0.0001"}
                        for at in funding_page(url, times)]
            return get
        base = 1_759_276_800_000
        published = [base + index * 8 * hour for index in range(4)]
        at = (base + 4 * 8 * hour) * NS  # the fifth settlement's hour
        def stamps(found):
            return tuple([update.ts_event // NS for update in part] for part in found)
        with self.assertRaises(warmup_read.FundingPending):
            warmup_read.settlements(IID, at, 3, None, binance_funding(published))
        # A contract that stopped trading settles no more: its last settlements are its history (#6322).
        self.assertEqual(stamps(warmup_read.settlements(IID, at, 3, None, binance_funding(published), ended=True)),
                         (published[-3:], []))
        # The settlement of T's hour, stamped T: the last of the history, and never streamed after on_start.
        on_the_hour = binance_funding([*published, base + 32 * hour])
        self.assertEqual(stamps(warmup_read.settlements(IID, at, 3, None, on_the_hour)),
                         ([*published[-2:], base + 32 * hour], []))
        # Stamped 13 ms after its hour, it is published but not yet known at T: it only follows the history.
        jittered = binance_funding([*published, base + 32 * hour + 13])
        self.assertEqual(stamps(warmup_read.settlements(IID, at, 3, None, jittered)),
                         (published[-3:], [base + 32 * hour + 13]))
        # A source that reads funding without a declared history waits for it all the same, and gets only it.
        with self.assertRaises(warmup_read.FundingPending):
            warmup_read.settlements(IID, at, 0, None, binance_funding(published))
        self.assertEqual(stamps(warmup_read.settlements(IID, at, 0, None, jittered)), ([], [base + 32 * hour + 13]))
        self.assertEqual(stamps(warmup_read.settlements(IID, at, 0, None, on_the_hour)), ([], []))
        # No settlement is due a minute before the hour.
        self.assertEqual(stamps(warmup_read.settlements(IID, at - 60_000 * NS, 3, None, binance_funding(published))),
                         (published[-3:], []))
        # Binance shortens the interval to 1 hour after a settlement (HOTUSDT 2026-11-03 00:00, 8 hours before): a
        # start at the next hour waits for that hour's settlement, which the last two's spacing does not make due.
        shortened = binance_funding(published, 1)
        with self.assertRaises(warmup_read.FundingPending):
            warmup_read.settlements(IID, at - 7 * 3_600_000 * NS, 3, None, shortened)
        self.assertEqual(stamps(warmup_read.settlements(IID, at - 7 * 3_600_000 * NS, 0, None,
                                                    binance_funding([*published, base + 25 * hour + 2], 1))),
                         ([], [base + 25 * hour + 2]))
        # It lengthens the interval to 4 hours after a settlement (HOTUSDT 2026-11-12 20:00, 1 hour before): no
        # settlement is due at the next hours, and a start there gets the history Binance holds.
        hourly = [base + 20 * hour + index * hour for index in range(5)]
        lengthened = binance_funding(hourly, 4)
        self.assertEqual(stamps(warmup_read.settlements(IID, (base + 25 * hour) * NS, 2, None, lengthened)),
                         (hourly[-2:], []))


SHARED = '''
from nautilus_trader.trading import Strategy


class Shared(Strategy):
    """Its instances share one log of the histories they receive and their on_start calls."""

    WARMUP = {"1-MINUTE": 2}
    LOG = []

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()
        self.iid, self.seen = str(instrument_id), self.LOG

    def on_historical_bars(self, bars):
        self.LOG.append(("history", self.iid))

    def on_start(self):
        self.LOG.append(("start", self.iid))

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected):
        return []
'''


class ReplayWarmupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        contract(self.root / "market", "AAAUSDT", np.arange(DAYS * 1440), [], seed=1)
        self.rows = read_market(self.root / "market", ["AAAUSDT"], "c" * 32, START * NS, END * NS)
        self.universe = {"AAAUSDT": ((0, 10**20),)}

    def tearDown(self):
        self.temp.cleanup()

    def replay(self, loaded, trade_start_ms):
        window = parse_window(utc_text(START * NS), utc_text(trade_start_ms * NS), utc_text(END * NS))
        output = self.root / f"out-{trade_start_ms}-{loaded.content_hash[:8]}"
        output.mkdir()
        finished, strategies, limitations = run.replay(self.rows, window, loaded, self.universe, output)
        finished.engine.dispose()
        return strategies["AAA"].seen, limitations

    def test_a_source_that_hands_its_warm_up_to_its_own_callback_is_refused(self):
        """#6644: the row is stamped before the start, so the callback dropped it without a word."""
        for callback in ("on_bar", "on_funding_rate"):
            with self.subTest(callback):
                path = self.root / f"handed_{callback}.py"
                path.write_text(WARMED.replace("DECLARED", "{'1-MINUTE': 2}").replace("ORDER_IN_HISTORY", "False")
                                .replace("ON_START", "pass").replace(
                    "        if False:\n", f"        self.{callback}(bars[0])\n        if False:\n", 1))
                strategy.clear_failures()
                self.addCleanup(strategy.clear_failures)
                self.replay(load_strategy(path, "Warmed", hashlib.sha256(path.read_bytes()).hexdigest()), START + DAY)
                self.assertEqual([(row["stage"], row["message"]) for row in strategy.FAILURES], [
                    (stage, f"{callback} got a row of the warm-up from the source itself: keep it where "
                            "on_historical_* hands it over") for stage in (callback, "on_historical_bars")])

    def test_each_history_arrives_once_adjacent_before_on_start_and_the_first_aggregated_bars_are_whole(self):
        loaded = source(self.root, {"1-MINUTE": 30, "15-MINUTE": 8, "1-HOUR": 0})
        ParquetDataCatalog(str(self.rows[0]["catalog_path"])).write_bars(
            aggregate(minutes(self.rows[0]), "1-HOUR", self.rows[0]["instrument_id"], 0))
        start = START + 3 * 3_600_000 + 7 * MIN  # inside a quarter and an hour
        seen, limitations = self.replay(loaded, start)
        at = start * NS
        histories = [event for event in seen if event[0] == "history"]
        self.assertEqual([event[1].split("-", 2)[2] for event in histories],
                         ["1-MINUTE-LAST-EXTERNAL", "15-MINUTE-LAST-EXTERNAL"])
        for event, (period, count) in zip(histories, (("1-MINUTE", 30), ("15-MINUTE", 8)), strict=True):
            first, last = warmup.history_range(at, period, count)
            self.assertEqual(event[2], list(range(first, last + 1, warmup.period_ns(period))))
            self.assertEqual(event[3], at)
        self.assertEqual(seen.index(next(event for event in seen if event[0] == "start")), 2)
        self.assertEqual(seen[2], ("start", at))
        self.assertFalse(any(event[0] == "bar" and event[2] < at for event in seen))
        # The first klines after T are Binance's whole buckets, minutes before T included, stamped as the history's.
        source_minutes = minutes(self.rows[0])
        for period in ("15-MINUTE", "1-HOUR"):
            expected = next(bar for bar in aggregate(source_minutes, period, self.rows[0]["instrument_id"], 0)
                            if bar.ts_event > at)
            first = next(event for event in seen if event[0] == "bar" and f"-{period}-" in event[1])
            self.assertEqual(first[2:], (expected.ts_event, str(expected.open), str(expected.high), str(expected.low),
                                         str(expected.close), str(expected.volume)))
        self.assertFalse(any("warm-up first holds" in item for item in limitations))

    def test_every_instance_warming_at_t_has_its_history_before_any_on_start(self):
        """#5323: as a Paper start (engine.paper_session.Session.start) and Live, in the order the instances were set
        up, so a source whose instances share state initializes it in the same order in all three."""
        symbols = ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
        for seed, symbol in enumerate(symbols[1:], 2):
            contract(self.root / "market", symbol, np.arange(DAYS * 1440), [], seed=seed)
        rows = read_market(self.root / "market", symbols, "c" * 32, START * NS, END * NS)
        path = self.root / "shared.py"
        path.write_text(SHARED)
        loaded = load_strategy(path, "Shared", hashlib.sha256(path.read_bytes()).hexdigest())
        window = parse_window(utc_text(START * NS), utc_text((START + 60 * MIN) * NS), utc_text(END * NS))
        output = self.root / "shared"
        output.mkdir()
        finished, strategies, _ = run.replay(rows, window, loaded, {symbol: ((0, 10**20),) for symbol in symbols},
                                             output)
        finished.engine.dispose()
        iids = [f"{symbol}-PERP.BINANCE" for symbol in symbols]
        self.assertEqual(strategies["AAA"].seen, [("history", iid) for iid in iids] + [("start", iid) for iid in iids])

    def test_an_instance_waits_for_its_history_and_without_one_the_replay_is_refused(self):
        # The export's daily bars: the first day is complete, the second is not.
        catalog = ParquetDataCatalog(str(self.rows[0]["catalog_path"]))
        catalog.write_bars(aggregate(minutes(self.rows[0]), "1-DAY", self.rows[0]["instrument_id"], 0))
        seen, limitations = self.replay(source(self.root, {"1-DAY": 1}), START + 3_600_000)
        self.assertEqual(seen[0][2], [(START + DAY) * NS - NS])
        self.assertEqual(seen[1], ("start", (START + DAY) * NS))
        self.assertTrue(any("warm-up first holds at 2026-01-02" in item for item in limitations), limitations)
        # The klines start with the contract's minutes: eight quarters first hold two hours in.
        seen, _ = self.replay(source(self.root, {"15-MINUTE": 8}), START)
        self.assertEqual(next(event for event in seen if event[0] == "start"), ("start", (START + 2 * 3_600_000) * NS))
        self.assertEqual(refused(self.replay, source(self.root, {"1-DAY": 2}), START + 3_600_000,
                                 error=Refusal).code, "WARMUP_INSUFFICIENT")

    def test_a_period_declared_without_history_needs_no_warm_up(self):
        """Its live bars are Binance's whole klines: an instance starts at its listing or the trading start."""
        listed = {**self.rows[0], "episode": {"start_ns": (START + 9 * 3_600_000 + 7 * MIN) * NS, "events": []}}
        whole = parse_window(utc_text(START * NS), None, utc_text(END * NS))
        self.assertEqual(run.plan_instances([listed], whole, source(self.root, {"4-HOUR": 0}), {})[0][0][1],
                         (START + 9 * 3_600_000 + 7 * MIN) * NS)

    def test_the_funding_history_arrives_before_on_start_and_the_start_waits_for_it(self):
        settlements = [START + hour * 3_600_000 for hour in range(0, 48, 8)]
        contract(self.root / "funded", "BBBUSDT", np.arange(DAYS * 1440), settlements, seed=2)
        self.rows = read_market(self.root / "funded", ["BBBUSDT"], "c" * 32, START * NS, END * NS)
        loaded = source(self.root, {"FUNDING": 2, "15-MINUTE": 0})

        def replayed(trade_start_ms):
            window = parse_window(utc_text(START * NS), utc_text(trade_start_ms * NS), utc_text(END * NS))
            output = self.root / f"funded-{trade_start_ms}"
            output.mkdir()
            finished, strategies, limitations = run.replay(self.rows, window, loaded, {"BBBUSDT": ((0, 10**20),)},
                                                           output)
            finished.engine.dispose()
            return strategies["BBB"].seen, limitations
        streamed = [update.to_dict() for update in run._small_events(self.rows[0], "FundingRateUpdate")]
        at = (START + 16 * 3_600_000) * NS  # the third settlement is at T: known then, so in the history
        seen, _ = replayed(at // NS)
        self.assertEqual(seen[:2], [("funding history", streamed[1:3], at), ("start", at)])
        self.assertEqual([event[1] for event in seen if event[0] == "funding"], streamed[3:])
        seen, _ = replayed(at // NS + MIN)
        self.assertEqual(seen[:2], [("funding history", streamed[1:3], at + MIN * NS), ("start", at + MIN * NS)])
        self.assertEqual([event[1] for event in seen if event[0] == "funding"], streamed[3:])
        # Two settlements are first known at the second (8 hours in).
        seen, limitations = replayed(START)
        self.assertEqual(seen[:2], [("funding history", streamed[:2], (START + 8 * 3_600_000) * NS),
                                    ("start", (START + 8 * 3_600_000) * NS)])
        self.assertTrue(any("warm-up first holds at 2026-01-01T08:00" in item for item in limitations), limitations)
        self.assertEqual(json.loads(json.dumps(streamed))[0]["rate"], "0.0001")

    def test_a_settlement_stamped_after_t_reaches_a_source_subscribed_in_on_start(self):
        """Binance stamps a settlement up to some milliseconds after its hour: at a start on that hour it is not in
        the history and arrives after on_start, which Paper and Live reproduce (engine.history, step 6)."""
        at = START + 16 * 3_600_000
        settlements = [START + hour * 3_600_000 + (2 if hour == 16 else 0) for hour in range(0, 48, 8)]
        contract(self.root / "jittered", "CCCUSDT", np.arange(DAYS * 1440), settlements, seed=3)
        self.rows = read_market(self.root / "jittered", ["CCCUSDT"], "c" * 32, START * NS, END * NS)
        self.universe = {"CCCUSDT": ((0, 10**20),)}
        for loaded in (source(self.root, {"FUNDING": 2}),
                       source(self.root, {"15-MINUTE": 0}, on_start="self.subscribe_funding_rates(self.iid)")):
            with self.subTest(declared=loaded.warmup, funding=loaded.funding):
                window = parse_window(utc_text(START * NS), utc_text(at * NS), utc_text(END * NS))
                output = self.root / f"jittered-{loaded.content_hash[:8]}"
                output.mkdir()
                finished, strategies, _ = run.replay(self.rows, window, loaded, self.universe, output)
                finished.engine.dispose()
                seen = strategies["CCC"].seen
                if loaded.funding:
                    self.assertEqual([update["ts_event"] for update in seen[0][1]],
                                     [stamp * NS for stamp in settlements[:2]])
                started = seen.index(("start", at * NS))
                self.assertEqual(seen[started + 1][0], "funding")
                self.assertEqual([event[1]["ts_event"] for event in seen if event[0] == "funding"],
                                 [stamp * NS for stamp in settlements[2:]])

    def test_a_settlement_stamped_t_reaches_a_source_once_whether_t_is_the_window_start_or_later(self):
        """A settlement stamped T itself is in a declared funding history and never streamed after on_start, at the
        window's start as at a later T (engine.history: on_start runs after the data stamped T). Each settlement thus
        reaches the source once: in its history when stamped at or before T, otherwise after on_start."""
        settlements = [START + hour * 3_600_000 for hour in range(0, 48, 8)]
        contract(self.root / "on-the-hour", "CCCUSDT", np.arange(DAYS * 1440), settlements, seed=3)
        self.rows = read_market(self.root / "on-the-hour", ["CCCUSDT"], "c" * 32, START * NS, END * NS)
        self.universe = {"CCCUSDT": ((0, 10**20),)}
        for declared, on_start in (({"15-MINUTE": 0}, "self.subscribe_funding_rates(self.iid)"),
                                   ({"FUNDING": 1}, "pass")):
            loaded = source(self.root, declared, on_start=on_start)
            for at in (START, START + 8 * 3_600_000):  # the window's start, and eight hours in
                with self.subTest(declared=declared, window_start=at == START):
                    window = parse_window(utc_text(START * NS), utc_text(at * NS), utc_text(END * NS))
                    output = self.root / f"on-the-hour-{at}-{loaded.content_hash[:8]}"
                    output.mkdir()
                    finished, strategies, _ = run.replay(self.rows, window, loaded, self.universe, output)
                    finished.engine.dispose()
                    seen = strategies["CCC"].seen
                    self.assertIn(("start", at * NS), seen)
                    history_stamps = [update["ts_event"] for event in seen if event[0] == "funding history"
                                      for update in event[1]]
                    streamed = [event[1]["ts_event"] for event in seen if event[0] == "funding"]
                    self.assertEqual(history_stamps, [at * NS] if loaded.funding else [])
                    self.assertEqual(streamed, [stamp * NS for stamp in settlements if stamp > at])

    def test_no_order_before_on_start_no_request_and_no_undeclared_aggregation(self):
        cases = (
            (source(self.root, {"15-MINUTE": 2}, order_in_history=True), "ORDER_RULE", "warm-up has ended"),
            (source(self.root, {"15-MINUTE": 0}, on_start=(
                "self.request_bars(BarType.from_str(f'{self.iid}-1-MINUTE-LAST-EXTERNAL'))")),
             "SUBSCRIPTION_OUTSIDE_CONTRACT", "declare history in WARMUP"),
            (source(self.root, {"15-MINUTE": 0}, on_start=(
                "self.subscribe_bars(BarType.from_str(f'{self.iid}-5-MINUTE-LAST-EXTERNAL'))")),
             "SUBSCRIPTION_OUTSIDE_CONTRACT", "a period WARMUP declares"),
            (source(self.root, {"15-MINUTE": 0}, on_start=(
                "self.subscribe_bars(BarType.from_str('ETHUSDT-PERP.BINANCE-15-MINUTE-LAST-EXTERNAL'))")),
             "SUBSCRIPTION_OUTSIDE_CONTRACT", "subscribe_bars of ETHUSDT-PERP.BINANCE, a contract this run does not hold"),
            (source(self.root, {"15-MINUTE": 0}, on_start=(
                "self.subscribe_mark_prices(BarType.from_str('ETHUSDT-PERP.BINANCE-15-MINUTE-LAST-EXTERNAL').instrument_id)")),
             "SUBSCRIPTION_OUTSIDE_CONTRACT", "subscribe_mark_prices of ETHUSDT-PERP.BINANCE"),
        )
        for loaded, code, text in cases:
            with self.subTest(code=code, text=text):
                caught = refused(self.replay, loaded, START + 3_600_000, error=Refusal)
                self.assertEqual(caught.code, code)
                self.assertIn(text, str(caught))


IID = "AAAUSDT-PERP.BINANCE"


def funding_page(url: str, times: list[int]) -> list[int]:
    """A stand-in for fapi/v1/fundingRate over one contract's settlement `times` (ms): without a
    startTime, the last `limit` at or before endTime; with one, the first `limit` in [startTime, endTime]."""
    query = dict(urllib.parse.parse_qsl(url.split("?")[1], strict_parsing=True))
    if "startTime" not in query:
        return [at for at in times if at <= int(query["endTime"])][-int(query["limit"]):]
    return [at for at in times if int(query["startTime"]) <= at <= int(query["endTime"])][:int(query["limit"])]


def binance(gaps=(), taker=False):
    """A stand-in for fapi/v1/klines: every kline in the asked window, `gaps` (open times in ms) left out, at most
    the asked limit a page; the URLs asked are kept."""
    asked = []

    def get(url, proxy_url):
        asked.append(url)
        query = dict(urllib.parse.parse_qsl(url.split("?")[1], strict_parsing=True))
        step = warmup.period_ns(next(period for period, name in klines.INTERVALS.items()
                                     if name == query["interval"])) // 1_000_000
        opens = [stamp for stamp in range(int(query["startTime"]), int(query["endTime"]) + 1, step)
                 if stamp not in gaps][:int(query["limit"])]
        rest = ["1239.4983", 7, "5.1111", "513.1444", "0"] if taker else []
        return [[stamp, "100.123", "101.2", "99.3", "100.4", "12.3456", stamp + step - 1, *rest] for stamp in opens]
    return get, asked


class KlineTests(unittest.TestCase):
    def test_klines_become_bars_stamped_at_their_close_page_by_page(self):
        get, asked = binance()
        start = 1_767_225_600_000 * NS  # 2026-01-01
        found = klines.bars(IID, "1-MINUTE", start, start + 2000 * 60_000 * NS - NS, (2, 3), None, get)
        self.assertEqual(len(found), 2000)
        # pages of klines.LIMIT, the last asking only what is left: each weighs 2, not 1 500's 10
        self.assertEqual([dict(urllib.parse.parse_qsl(url.split("?")[1]))["limit"] for url in asked],
                         ["499", "499", "499", "499", "4"])
        self.assertEqual([bar.ts_event for bar in found[:2]], [start + 60_000 * NS - NS, start + 120_000 * NS - NS])
        self.assertEqual(found[-1].ts_event, start + 2000 * 60_000 * NS - NS)
        self.assertEqual((str(found[0].bar_type), str(found[0].open), str(found[0].volume)),
                         (f"{IID}-1-MINUTE-LAST-EXTERNAL", "100.12", "12.346"))

    def test_a_symbol_of_any_script_is_percent_encoded_in_the_url(self):
        get, asked = binance()
        start = 1_767_225_600_000 * NS
        found = klines.bars("币安人生USDT-PERP.BINANCE", "1-MINUTE", start, start + 2 * 60_000 * NS - NS, (2, 3), None,
                            get)
        self.assertEqual(len(found), 2)
        self.assertTrue(asked[0].isascii())
        self.assertIn("symbol=%E5%B8%81%E5%AE%89%E4%BA%BA%E7%94%9FUSDT&", asked[0])

    def test_t_is_a_whole_minute_at_least_half_a_minute_ahead(self):
        minute = 60_000 * NS
        self.assertEqual(warmup_venue.start_at(10 * minute + 29_000 * NS), 11 * minute)
        self.assertEqual(warmup_venue.start_at(10 * minute + 31_000 * NS), 12 * minute)
        self.assertEqual(warmup_venue.start_at(10 * minute), 11 * minute)


def laid(root: str, period: str) -> list:
    """The bars of `period` the engine answers from the run's Catalog in the contract's turn, whose files then leave it."""
    turns = warmup_venue.Turns()
    turns.held[str(IID)] = {"files": turns.lay(str(IID), ("early", "at-t"), [])}
    found = ParquetDataCatalog(root).query_bars([f"{IID}-{period}-LAST-EXTERNAL"])
    turns.leave(IID)
    return found


class FetchTests(unittest.TestCase):
    DECLARED = (("1-MINUTE", 3), ("15-MINUTE", 2), ("1-DAY", 0))

    def setUp(self):
        history.clear()  # rows another test's pre-read or prime held would hide the gaps planted here
        self.addCleanup(history.clear)

    def test_a_read_is_tried_again_on_network_errors_until_the_deadline_and_never_on_others(self):
        now = [0]
        answers = [OSError("reset"), OSError("reset"), "read"]
        with mock.patch.object(warmup_venue.time, "time_ns", lambda: now[0]), \
                mock.patch.object(warmup_venue.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + int(seconds * 1e9))):
            def read():
                found = answers.pop(0)
                if isinstance(found, BaseException):
                    raise found
                return found
            self.assertEqual(warmup_venue.read_until(read, 5 * history.SECOND_NS, history.SECOND_NS), "read")
            answers[:] = [OSError("reset")] * 5
            with self.assertRaises(OSError):  # tried at 0 s, 1 s and 2 s of a 3 s deadline
                warmup_venue.read_until(read, now[0] + 3 * history.SECOND_NS, history.SECOND_NS)
            self.assertEqual(len(answers), 2)
            answers[:] = [ValueError("an answer REST changed"), "read"]
            with self.assertRaises(ValueError):
                warmup_venue.read_until(read, now[0] + 10 * history.SECOND_NS, history.SECOND_NS)

    def test_the_catalog_holds_every_request_once_and_each_request_gets_its_bars(self):
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS  # seven minutes into a quarter and a day
        with tempfile.TemporaryDirectory() as root:
            get, _ = binance()
            answers, settled, _ = warmup_read.fetch(IID, at, self.DECLARED, (2, 3), Path(root), None, get)
            planned = history.requests(at, self.DECLARED)
            self.assertEqual([(role, period) for role, period, _, _ in planned],
                             [("history", "1-MINUTE"), ("history", "15-MINUTE")])
            for (_, period, first, last), found in zip(planned, answers, strict=True):
                self.assertEqual([bar.ts_event for bar in found], list(range(first, last + 1, warmup.period_ns(period))))
            self.assertEqual(len(laid(root, "1-MINUTE")), 3)
            self.assertEqual(len(laid(root, "15-MINUTE")), 2)
            self.assertEqual(list((Path(root) / "data" / "bars").iterdir()), [], "back on the shelf")

    def test_a_paper_recovery_back_fills_binance_s_klines_since_its_cut_and_its_history_ends_before_it(self):
        """docs/plans/venue-klines-20261208.zh.md: a recovery reads the klines of the buckets the interruption completed,
        closing from the end of the bucket its checkpoint was cut in through T, and the minutes since that bucket; the
        source knew the history before that bucket."""
        day = 1_767_225_600_000 * NS
        minute = 60_000 * NS
        at, cut_bucket = day + 37 * minute, day  # T in the third quarter, the cut in the first
        since = {"15-MINUTE": cut_bucket}
        planned = history.requests(at, self.DECLARED, since)
        self.assertEqual(planned, [("history", "1-MINUTE", *warmup.history_range(at, "1-MINUTE", 3)),
                                   ("history", "15-MINUTE", *warmup.history_range(cut_bucket, "15-MINUTE", 2)),
                                   ("backfill", "15-MINUTE", cut_bucket + 15 * minute - NS, at - NS),
                                   ("minutes", "1-MINUTE", cut_bucket + minute - NS, at - NS)])
        self.assertEqual([role for role, *_ in history.requests(at, self.DECLARED)], ["history", "history"])
        with tempfile.TemporaryDirectory() as root:
            answers, _, _ = warmup_read.fetch(IID, at, self.DECLARED, (2, 3), Path(root), None, binance()[0], since=since)
        self.assertEqual([bar.ts_event for bar in answers[1]], [cut_bucket - 15 * minute - NS, cut_bucket - NS])
        self.assertEqual([bar.ts_event for bar in answers[2]], [cut_bucket + 15 * minute - NS, cut_bucket + 30 * minute - NS])
        self.assertEqual([bar.ts_event for bar in answers[3]], list(range(cut_bucket + minute - NS, at, minute)))

    def test_the_trades_and_taker_buys_come_with_the_klines_read_and_ask_nothing_more(self):
        """engine.flow: of each longer history and back-fill, one a bar with the bar's own values, the same whether the
        pre-read held the rows; the taker buys at the contract's size precision as the bar's volume."""
        minute, at = 60_000 * NS, 1_767_225_600_000 * NS + 37 * 60_000 * NS
        since = {"15-MINUTE": at - 37 * minute}
        found = []
        for flows, pre in ((None, False), ({}, False), ({}, True)):
            history.clear()
            get, asked = binance(taker=True)
            if pre:
                warmup_read.preread([IID], self.DECLARED, 0, at - 45 * history.SECOND_NS, None, get)
            with tempfile.TemporaryDirectory() as root:
                if pre:
                    warmup_read.fetch(IID, at, self.DECLARED, (2, 3), Path(root), None, get, since=since, prime=True,
                                      flows=flows)
                answers, _, _ = warmup_read.fetch(IID, at, self.DECLARED, (2, 3), Path(root), None, get, since=since,
                                                  flows=flows)
            found.append((flows, answers, asked))
        self.assertEqual(found[0][2], found[1][2], "the same requests")
        for flows, answers, _ in found[1:]:
            self.assertEqual(set(flows), {("history", "15-MINUTE"), ("backfill", "15-MINUTE")})
            for key, bars in ((("history", "15-MINUTE"), answers[1]), (("backfill", "15-MINUTE"), answers[2])):
                self.assertEqual(len(flows[key]), 2)
                for data, bar in zip(flows[key], bars, strict=True):
                    row = data.data
                    self.assertEqual([str(getattr(row, name)) for name in ("bar_type", "close", "volume", "ts_event")],
                                     [str(getattr(bar, name)) for name in ("bar_type", "close", "volume", "ts_event")])
                    self.assertEqual((row.count, str(row.quote_volume), str(row.taker_buy_base_volume),
                                      str(row.taker_buy_quote_volume)), (7, "1239.4983", "5.111", "513.1444"))
                    self.assertEqual(data.data_type, flow.data_type(bar.bar_type))

    def test_a_pre_read_leaves_t_only_the_bars_closed_since_and_changes_no_answer(self):
        """docs/plans/paced-two-phase-warmup-20261203.zh.md: what the pre-read holds and what T reads are made bars
        together, the same bars, catalog and answers as one read at T; a period's cut is on its own boundaries."""
        day = 1_767_225_600_000 * NS
        self.addCleanup(history.clear)
        # (declared, T, seconds before T it pre-reads, its reads, the first open of each read T then makes, the
        # requests prime bounds, a recovery's cut: its minutes since are pre-read too, the histories written before T:
        # those the pre-read holds whole, #6705)
        for declared, at, before, reads, asks, primed, cut_ns, early in (
                (self.DECLARED, day + 7 * 60_000 * NS, 45, 2, [day + 6 * 60_000 * NS], 1, None, ["15-MINUTE"]),
                # the cut 10:34 holds 5-minute bars to the one that opened 10:25; T reads the one that opened 10:30
                ((("5-MINUTE", 3),), day + 36 * 60_000 * NS, 70, 1, [day + 30 * 60_000 * NS], 0, None, []),
                ((("5-MINUTE", 3),), day + 36 * 60_000 * NS, 45, 2, [day + 35 * 60_000 * NS], 1, day + 11 * 60_000 * NS,
                 ["5-MINUTE"]),
                # a bucket still open at T back-fills nothing, so its minutes are not read
                ((("1-HOUR", 1),), day + 126 * 60_000 * NS, 45, 1, [], 0, day + 121 * 60_000 * NS, ["1-HOUR"]),
                # #4222: a one-minute history alone bounds prime's read by its first bar's close, not its open
                ((("1-MINUTE", 3),), day + 7 * 60_000 * NS, 45, 1, [day + 6 * 60_000 * NS], 1, None, [])):
            found, since = [], {"5-MINUTE": day + 10 * 60_000 * NS} if primed and cut_ns else None
            for pre, prime in ((False, False), (True, False), (True, True)):
                history.clear()
                get, asked = binance()
                if pre:
                    summary = warmup_read.preread([IID], declared, 0, at - before * history.SECOND_NS, None, get,
                                                  cut_ns=cut_ns)
                    self.assertEqual((summary["reads"], summary["failed"]), (reads, 0))
                    asked.clear()
                with tempfile.TemporaryDirectory() as root:
                    if prime:  # the minutes up to T - 1 min, written and held before T; T writes only the rest
                        ranges = warmup_read.fetch(IID, at, declared, (2, 3), Path(root), None, get, since=since, prime=True)
                        cut = at - history.MINUTE_NS - 1_000_000
                        minutes = [last for period, _, last in ranges if period == "1-MINUTE"]
                        self.assertEqual(minutes, [cut] * primed)
                        self.assertEqual([period for period, *_ in ranges if period != "1-MINUTE"], early)
                    answers, _, _ = warmup_read.fetch(IID, at, declared, (2, 3), Path(root), None, get, since=since)
                    period = declared[0][0] if len(declared) == 1 else "1-MINUTE"
                    # what the engine requests: the history alone, not a recovery's back-fill
                    first, last = next(row[2:] for row in history.requests(at, declared, since) if row[:2] == ("history", period))
                    bars = [bar for bar in laid(root, period) if first <= bar.ts_event <= last]
                    self.assertEqual(len(bars), dict(declared)[period])
                found.append(([[bar.to_dict() for bar in part] for part in answers], [bar.to_dict() for bar in bars]))
                if pre:  # T asks only for what closed after the cut
                    self.assertEqual([dict(urllib.parse.parse_qsl(url.split("?")[1]))["startTime"] for url in asked],
                                     [str(first // NS) for first in asks])
            self.assertEqual(found[0], found[1])
            self.assertEqual(found[0], found[2])

    def test_a_primed_cache_subscribes_the_first_live_minute_once_every_primed_request_is_answered(self):
        """#4143: prime requests the minutes up to T - 1 min in the warm-up's order and subscribes then; a warm-up's
        own answer is not taken for one, and the check still holds the first live minute to T + 1 min."""
        self.addCleanup(history.clear)
        minute = 60_000 * NS
        at = 1_767_225_600_000 * NS + 7 * minute
        kind = BarType.from_str(f"{IID}-1-MINUTE-LAST-EXTERNAL")

        def closing(*ends):  # one-minute bars closing at these times
            return [Bar(kind, *(Price.from_str("1.00"),) * 4, Quantity.from_str("1.000"), end - NS, end - NS)
                    for end in ends]

        actor, source = warmup_venue.WarmupActor(), mock.Mock()
        cut = at - minute - NS
        with mock.patch.object(actor, "request_bars") as request, mock.patch.object(actor, "subscribe_bars") as subscribe:
            actor.prime(source, IID, at, [(at - 7 * minute + minute - NS, cut), (at - 2 * minute - NS, cut)])
            self.assertEqual(request.call_count, 2)
            actor.on_historical_bars(closing(*range(at - 6 * minute, at - minute + 1, minute)))
            subscribe.assert_not_called()
            subscribe.assert_not_called()
            actor.on_historical_bars(closing(at - 2 * minute, at - minute))
            subscribe.assert_called_once_with(kind)
        actor.on_bar(closing(at)[0])  # the minute closing at T, live: not the first after T
        source._warming_failed.assert_not_called()
        actor.on_bar(closing(at + 2 * minute)[0])
        self.assertEqual(source._warming_failed.call_args.args[0], "WARMUP_NOT_ADJACENT")

    def test_the_limit_leaves_time_for_what_the_source_subscribes_once_started(self):
        """#6705: T + 55 s, but T + 45 s when the first live minute ends an hour (a settlement, which Paper hears only
        once started) or a declared longer kline is not held, or the node started too late for all. One that closes at T is, from
        T + 3 s (#6904)."""
        self.addCleanup(history.clear)
        minute, hour = 60_000 * NS, 1_767_225_600_000 * NS
        declared = (("1-MINUTE", 2), ("5-MINUTE", 3))
        for name, at, held, limit in (("late", hour + 7 * minute, None, 45), ("held", hour + 7 * minute, True, 55),
                                      ("not held", hour + 7 * minute, False, 45), ("closes at T", hour + 5 * minute, True, 55),
                                      ("closes at T, primed late", hour + 5 * minute, True, 45),
                                      ("closes at T + 1 min", hour + 4 * minute, True, 55), ("hour", hour + 59 * minute, True, 45)):
            with self.subTest(name):
                history.clear()
                actor, source = warmup_venue.WarmupActor(), warmup_venue.Warming()
                warmup_venue.Warming._warming_setup(source, "R1-BTCUSDT", IID, at, declared, 0, mock.Mock())
                source._warming_state = lambda: history.STATES["R1-BTCUSDT"]  # type: ignore[method-assign]
                with mock.patch.object(actor, "subscribe_bars"), mock.patch.object(actor, "subscribe_mark_prices") as marks:
                    if held is not None:
                        actor.hold(IID, at, declared[:1 + held])
                        marks.assert_called_once_with(IID)
                        if "primed late" not in name:
                            actor.closing.append((IID, at, declared[:1 + held]))
                    actor.follow(source, IID, at)
                    with mock.patch.object(warmup_venue.WarmupActor, "clock", mock.Mock(**{"timestamp_ns.return_value": at + 3_000 * NS})):
                        actor.hold_closed()
                self.assertEqual(source._warming_limit(), limit * history.SECOND_NS)

    def test_the_first_live_bar_refuses_what_is_still_warming(self):
        """#6705: the bar decides, before the limit too, as on a clock behind Binance's; one closing at T does not,
        and an instance that has warmed is left alone. A longer kline closing with the first minute counts as well."""
        minute = 60_000 * NS
        at = 1_767_225_600_000 * NS + 59 * minute
        for period in ("1-MINUTE", "1-HOUR"):
            with self.subTest(period):
                self.addCleanup(history.clear)
                actor, sources = warmup_venue.WarmupActor(), {}
                for name in ("BTC", "ETH"):
                    sources[name] = source = warmup_venue.Warming()
                    iid, sid = InstrumentId.from_str(f"{name}USDT-PERP.BINANCE"), f"R1-{name}"
                    warmup_venue.Warming._warming_setup(source, sid, iid, at, (("1-MINUTE", 2),), 0, mock.Mock())
                    source._warming_state = functools.partial(history.STATES.get, sid)  # type: ignore[method-assign]
                    source._warming_failed = mock.Mock()  # type: ignore[method-assign]
                    with mock.patch.object(actor, "subscribe_bars"):
                        actor.follow(source, iid, at)
                history.STATES["R1-BTC"]["done"] = True

                def closing(end, period="1-MINUTE"):
                    return Bar(BarType.from_str(f"BTCUSDT-PERP.BINANCE-{period}-LAST-EXTERNAL"),
                               *(Price.from_str("1.00"),) * 4, Quantity.from_str("1.000"), end - NS, end - NS)
                actor.on_bar(closing(at))
                sources["ETH"]._warming_failed.assert_not_called()
                actor.on_bar(closing(at + minute, period))
                actor.on_bar(closing(at + minute))
                sources["BTC"]._warming_failed.assert_not_called()
                [refused] = sources["ETH"]._warming_failed.call_args_list
                self.assertEqual(refused.args[0], "WARMUP_TIMEOUT")
                self.assertIn("had not completed when the first live bar came after", refused.args[1])
                history.clear()

    def test_longer_klines_are_subscribed_before_t_and_handed_to_the_source(self):
        """#6807: the declared klines that close no sooner than T + 1 min are subscribed at prime time; one closing at
        T from T + 3 s (#6904), when its live bar has passed, and none is taken for the first live minute."""
        self.addCleanup(history.clear)
        minute = 60_000 * NS
        at = 1_767_225_600_000 * NS + 15 * minute + 4 * minute
        kinds = [BarType.from_str(f"{IID}-{period}-LAST-EXTERNAL") for period in ("5-MINUTE", "1-HOUR")]
        declared = (("1-MINUTE", 2), ("5-MINUTE", 3), ("1-HOUR", 2))
        actor, source = warmup_venue.WarmupActor(), mock.Mock()
        with mock.patch.object(actor, "subscribe_bars") as subscribe, mock.patch.object(actor, "subscribe_mark_prices"):
            actor.hold(IID, at, declared)
            self.assertEqual([call.args[0] for call in subscribe.call_args_list], kinds)
            actor.follow(source, IID, at)
            actor.on_bar(Bar(kinds[0], *(Price.from_str("1.00"),) * 4, Quantity.from_str("1.000"), at + minute - NS, at + minute))
            self.assertEqual(actor.following[str(IID)][0], at)  # the first live minute is still to come
            subscribe.reset_mock()
            actor.holding.clear()
            actor.hold(IID, at + minute, declared)  # T closes a five-minute kline, not an hourly one
            self.assertEqual([call.args[0] for call in subscribe.call_args_list], kinds[1:])
            subscribe.reset_mock()
            actor.holding.clear()
            with mock.patch.object(warmup_venue, "STREAMS", 1):  # one free: the minutes' own are not taken
                actor.hold(IID, at, declared)
            self.assertEqual([call.args[0] for call in subscribe.call_args_list], kinds[:1])

    def test_klines_that_closed_at_t_are_subscribed_after_every_contracts_minutes(self):
        """#6904: from T + 3 s, once; a contract whose prime failed has its minutes subscribed then, and they go first."""
        self.addCleanup(history.clear)
        at, declared = 1_767_225_600_000 * NS + 5 * 60_000 * NS, (("1-MINUTE", 2), ("5-MINUTE", 3))
        actor, iids, now = warmup_venue.WarmupActor(), [InstrumentId.from_str(f"{name}USDT-PERP.BINANCE") for name in ("BTC", "ETH")], [0]
        for iid in iids:
            warmup_venue.Warming._warming_setup(warmup_venue.Warming(), f"R1-{iid}", iid, at, declared, 0, mock.Mock())
        with (mock.patch.object(actor, "subscribe_bars") as subscribe, mock.patch.object(actor, "subscribe_mark_prices"),
              mock.patch.object(warmup_venue.WarmupActor, "clock", mock.Mock(**{"timestamp_ns.side_effect": lambda: now[0]}))):
            for iid in iids:
                actor.hold(iid, at, declared)
                actor.closing.append((iid, at, declared))
            actor.follow(mock.Mock(), iids[0], at)
            for now[0] in (at, at + 3_000 * NS):
                actor.follow_reads()
            actor.follow(mock.Mock(), iids[1], at)
            actor.follow_reads()
            actor.follow_reads()
        self.assertEqual([str(call.args[0]) for call in subscribe.call_args_list],
                         [f"{iid}-{period}-LAST-EXTERNAL" for period in ("1-MINUTE", "5-MINUTE") for iid in iids])

    def test_the_read_at_t_waits_for_its_contracts_prime(self):
        """A node started after T - 45 s primes at once: the read at T + 15 s must not write the Catalog beside it."""
        import concurrent.futures
        from types import SimpleNamespace
        self.addCleanup(history.clear)
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS
        primed, order = concurrent.futures.Future(), []
        fetch = mock.Mock(side_effect=lambda *_, **__: order.append("fetch") or ([], [], []))
        source = warmup_venue.Warming()
        warmup_venue.Warming._warming_setup(source, "R1-BTCUSDT", IID, at, (("1-DAY", 2),), 0, fetch)
        state = history.STATES["R1-BTCUSDT"]
        state["priming"] = primed
        clock = mock.Mock(timestamp_ns=mock.Mock(return_value=at + warmup_venue.SETTLE_NS))
        source._warming_state, source._warming_clock = (lambda: state), (lambda: clock)  # type: ignore[method-assign]
        instrument = SimpleNamespace(price_precision=1, size_precision=3)
        cache = SimpleNamespace(__get__=lambda *_: SimpleNamespace(instrument=lambda _: instrument))
        with (mock.patch.object(warmup_venue, "Strategy", SimpleNamespace(cache=cache)),
              mock.patch.object(history, "ACTORS", [mock.Mock(holding={})])):
            source._warming_go()
        with self.assertRaises(concurrent.futures.TimeoutError):  # held by the prime
            state["thread"].result(0.2)
        self.assertEqual(order, [])
        order.append("primed")
        primed.set_result([])
        state["thread"].exception(READ_WAIT_S)
        self.assertEqual(order, ["primed", "fetch"])

    def test_a_source_gets_its_histories_in_the_order_declared_though_some_were_asked_for_before_t(self):
        """#6705: a history that closed long before T is answered before T and held; at T the source receives every history
        in the order declared, as when all are requested then, and only the others are requested."""
        minute, day = 60_000 * NS, 1_767_225_600_000 * NS
        # at a day's start a quarter and the day close at T, at a quarter's only the quarter: requested at T
        for at, early in ((day + 7 * minute, ["15-MINUTE", "1-DAY"]), (day, []), (day + 15 * minute, ["1-DAY"])):
            history.clear()
            declared, get = (("1-MINUTE", 2), ("15-MINUTE", 2), ("1-DAY", 3)), binance(taker=True)[0]
            warmup_read.preread([IID], declared, 0, at - 60 * history.SECOND_NS, None, get)
            with tempfile.TemporaryDirectory() as root:
                actor, source, seen = warmup_venue.WarmupActor(), warmup_venue.Warming(), []
                self.addCleanup(history.clear)
                asked: list = []  # the requests the engine holds, answered from the run's Catalog in turn

                def request(_, kind, start, end, asked=asked):
                    asked.append((kind, round(start.timestamp() * 1000) * NS, round(end.timestamp() * 1000) * NS))

                def answer(root=root, asked=asked, source=source, actor=actor):
                    while asked:
                        kind, first, last = asked.pop(0)
                        bars = ParquetDataCatalog(root).query_bars([str(kind)], start=first, end=last)
                        found = actor if actor.priming.get(str(kind)) else source
                        found.on_historical_bars(bars)

                warmup_venue.Warming._warming_setup(source, "R1-BTCUSDT", IID, at, declared, 0, functools.partial(
                    warmup_read.fetch, catalog=Path(root), proxy_url=None, get=get))
                state = history.STATES["R1-BTCUSDT"]
                source._warming_state = lambda state=state: state  # type: ignore[method-assign]
                source._warming_clock = lambda at=at: mock.Mock(timestamp_ns=lambda: at)  # type: ignore[method-assign]
                source._source_on_historical_bars = lambda bars, seen=seen: seen.append(  # type: ignore[method-assign]
                    [bar.to_dict() for bar in bars])
                source._runner_reads_flow = (True, False)
                source._source_on_historical_data = lambda rows, seen=seen: seen.append(  # type: ignore[method-assign]
                    [row.data.to_dict() for row in rows])
                source._warming_begin = lambda: None  # type: ignore[method-assign]
                strategy = mock.Mock(request_bars=request)
                strategy.cache.__get__ = lambda *_: mock.Mock(instrument=lambda _: mock.Mock(price_precision=2, size_precision=3))
                strategy.strategy_id.__get__ = lambda *_: "R1-BTCUSDT"
                with (mock.patch.object(warmup_venue, "Strategy", strategy), mock.patch.object(history, "Strategy", strategy),
                      mock.patch.object(actor, "request_bars", lambda kind, start, end: request(None, kind, start, end)),
                      mock.patch.object(actor, "subscribe_bars")):
                    source._warming_prime()
                    state["priming"].result(READ_WAIT_S)
                    actor.follow_reads()
                    self.assertEqual(sorted(state["early"]), sorted(early))
                    answer()
                    self.assertEqual(seen, [], "nothing reaches the source before T")
                    with mock.patch.object(warmup_read.flow, "of_kline", wraps=warmup_read.flow.of_kline) as made:
                        source._warming_go()
                        state["thread"].result(READ_WAIT_S)
                    self.assertEqual({str(call.args[0].bar_type) for call in made.call_args_list},
                                     {f"{IID}-{period}-LAST-EXTERNAL" for period in {"15-MINUTE", "1-DAY"} - set(early)},
                                     "a history written before T has its trades and taker buys too")
                    actor.follow_reads()
                    self.assertEqual([str(kind) for kind, _, _ in asked],
                                     [f"{IID}-{period}-LAST-EXTERNAL" for period, _ in declared if period not in early])
                    answer()
                self.assertTrue(state["done"])
                flows: dict = {}
                again, _, _ = warmup_read.fetch(IID, at, declared, (2, 3), Path(root) / "again", None, get, flows=flows)
                expected = []
                for (period, _), bars in zip(declared, again, strict=True):
                    expected += [[bar.to_dict() for bar in bars]] + [[row.data.to_dict() for row in rows]
                                 for (_, kind), rows in flows.items() if kind == period]
                self.assertEqual(seen, expected)
                self.assertEqual((actor.turns.held, list((Path(root) / "data" / "bars").iterdir())), ({}, []))

    def test_the_run_catalog_holds_a_few_contracts_at_a_time_and_an_unanswered_one_does_not_hold_the_others(self):
        """#6705: rc7 lists the whole Catalog for every request."""
        turns, asked = warmup_venue.Turns(), []

        def source(name, **state):
            return mock.Mock(_warming_state=lambda: {"instrument_id": name, "done": False, **state})

        for name in ("A", "B", "GONE", "C", "D"):
            turns.take(source(name, done=name == "GONE"), ("at-t",), 2, functools.partial(asked.append, name))
        self.assertEqual(asked, ["A", "B"])
        turns.answered("A")
        self.assertEqual(asked, ["A", "B"], "one of its two answers")
        turns.answered("A")
        self.assertEqual(asked, ["A", "B", "C"], "a contract whose warm-up is over takes no turn")
        turns.take(source("B"), ("at-t",), 1, functools.partial(asked.append, "B at T"))
        turns.answered("C")
        turns.answered("C")
        self.assertEqual(asked, ["A", "B", "C", "D", "B at T"], "a contract goes on with a turn that has not ended")
        self.assertEqual(turns.held["B"]["left"], 3)
        turns.take(source("E"), ("at-t",), 1, functools.partial(asked.append, "E"))
        later = time.monotonic_ns() + turns.STUCK_NS
        with mock.patch.object(warmup_venue.time, "monotonic_ns", lambda: later):
            turns.advance()
        self.assertEqual(asked[-1], "E")

    def test_a_failed_read_is_tried_again_on_an_alert_until_the_deadline(self):
        """A network failure is read again RETRY_NS later, never past the limit, and what a read is followed by runs on
        the node's thread (WarmupActor.follow_reads)."""
        self.addCleanup(history.clear)
        at, now = 1_767_225_600_000 * NS, [0]
        source, actor = warmup_venue.Warming(), warmup_venue.WarmupActor()
        warmup_venue.Warming._warming_setup(source, "R1-BTCUSDT", IID, at, (("1-MINUTE", 2),), 0, mock.Mock())
        state, clock = history.STATES["R1-BTCUSDT"], mock.Mock(timestamp_ns=lambda: now[0])
        source._warming_state, source._warming_clock = (lambda: state), (lambda: clock)  # type: ignore[method-assign]
        source._warming_failed = mock.Mock()  # type: ignore[method-assign]
        state["read"], state["thread"] = mock.Mock(side_effect=OSError("reset")), concurrent.futures.Future()
        actor.when_read(state["thread"], source._warming_wait, source)
        actor.follow_reads()
        clock.set_time_alert_ns.assert_not_called()  # the read has not ended
        now[0] = at + warmup_venue.SETTLE_NS
        state["thread"].set_exception(OSError("reset"))
        clock.set_time_alert_ns.assert_not_called()  # not on the pool's thread
        actor.follow_reads()
        clock.set_time_alert_ns.assert_called_once_with("runner-warmup-again", now[0] + warmup_venue.RETRY_NS,
                                                        source._warming_again)
        source._warming_again()
        state["thread"].exception(READ_WAIT_S)
        minute_limit = source._warming_limit()
        now[0] = at + minute_limit - warmup_venue.RETRY_NS
        with mock.patch.object(warmup_venue.WarmupActor, "clock", new_callable=mock.PropertyMock, create=True) as own:
            while not state["done"]:  # the future's callback may still be on its way
                actor.follow_reads()
        own.return_value.cancel_timer.assert_called_once_with("runner-warmup-reads")
        self.assertEqual(source._warming_failed.call_args.args[0], "WARMUP_TIMEOUT")
        self.assertIn("could not be read (OSError: reset)", source._warming_failed.call_args.args[1])

    def test_a_contract_without_minute_warm_up_subscribes_its_first_live_minute_at_prime_time(self):
        """A source that declares only longer periods (or none) has no one-minute history to prime, so _warming_prime
        subscribes the first live minute check at T - PRIME_LEAD_NS instead of waiting until T + FOLLOW_NS (where 200
        streams at 300 ms each miss T + 1 min and fail WARMUP_NOT_ADJACENT); one that warms minutes still primes."""
        from types import SimpleNamespace
        self.addCleanup(history.clear)
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS
        instrument = SimpleNamespace(price_precision=1, size_precision=3)
        cache = SimpleNamespace(__get__=lambda *_: SimpleNamespace(instrument=lambda _: instrument))

        for sid, declared, since, follows_now, reads in (
            ("R1-DAY", (("1-DAY", 8),), None, True, True),  # its history is written before T beside it (#6705)
            ("R1-NONE", (), None, True, False),
            ("R1-MIN1", (("1-MINUTE", 1),), None, True, False),
            ("R1-SINCE1M", (("1-DAY", 8),), {"1-MINUTE": at - 60_000 * NS}, True, True),
            ("R1-MIN2", (("1-MINUTE", 2),), None, False, True),
        ):
            fetch, clock, actor = mock.Mock(return_value=[]), mock.Mock(), mock.Mock()
            source = warmup_venue.Warming()
            warmup_venue.Warming._warming_setup(source, sid, IID, at, declared, 0, fetch, since=since)
            state = history.STATES[sid]
            source._warming_state, source._warming_clock = (lambda s=state: s), (lambda c=clock: c)  # type: ignore[method-assign]
            clock.timestamp_ns.return_value = at - warmup_venue.PRIME_LEAD_NS
            with (mock.patch.object(history, "ACTORS", [actor]),
                  mock.patch.object(warmup_venue, "Strategy", SimpleNamespace(cache=cache))):
                source._warming_prime()
                clock.timestamp_ns.return_value = at - warmup_venue.SETTLE_NS + 1  # too late for longer klines (#6807)
                with mock.patch.object(warmup_venue.POOL, "submit"):
                    primed, state["priming"] = state["priming"], None
                    late = mock.Mock()
                    with mock.patch.object(history, "ACTORS", [late]):
                        source._warming_prime()
                    late.hold.assert_not_called()
                    state["priming"] = primed
            actor.hold.assert_called_once_with(IID, at, declared)
            actor.closing.append.assert_called_once_with((IID, at, declared))
            clock.timestamp_ns.return_value = at - 40 * history.SECOND_NS  # primed late: those closing at T are the source's (#6904)
            tardy = mock.Mock()
            with (mock.patch.object(history, "ACTORS", [tardy]), mock.patch.object(warmup_venue.POOL, "submit"),
                  mock.patch.object(warmup_venue, "Strategy", SimpleNamespace(cache=cache))):
                primed, state["priming"] = state["priming"], None
                source._warming_prime()
                state["priming"] = primed
            tardy.hold.assert_called_once_with(IID, at, declared)
            tardy.closing.append.assert_not_called()
            if follows_now:
                actor.follow.assert_called_once_with(source, IID, at)
            else:
                actor.follow.assert_not_called()
            if reads:
                state["priming"].result(READ_WAIT_S)
                actor.when_read.assert_called_once_with(state["priming"], source._warming_primed, source)
            else:
                self.assertIsNone(state["priming"])
                actor.when_read.assert_not_called()

    def test_a_completed_warm_up_releases_what_only_the_warm_up_reads(self):
        """#4267: a Paper or Live warm-up's histories, and once every instance has warmed the pre-read, the primed
        minutes and the funding table, are not held for the whole run; the warm minutes a recovery's back-fill checks
        stay, and the source's journal still sees what it was handed."""
        self.addCleanup(history.clear)
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS
        sources, seen = [], []
        for sid in ("R1-BTCUSDT", "R1-ETHUSDT"):
            source = warmup_venue.Warming()
            warmup_venue.Warming._warming_setup(source, sid, IID, at, (("1-MINUTE", 2),), 0, mock.Mock())
            state = history.STATES[sid]
            state.update(requested=True, thread=mock.Mock(), received={("history", "1-MINUTE"): ["bar"]},
                         delivered={"1-MINUTE": ["bar"]},
                         expected={("history", "1-MINUTE"): ["bar"], ("backfill", "15-MINUTE"): ["kline"]})
            source._warming_state = lambda state=state: state  # type: ignore[method-assign]
            source._warming_clock = mock.Mock  # type: ignore[method-assign]
            source._warming_begin = lambda state=state: seen.append(dict(state["delivered"]))  # type: ignore[method-assign]
            sources.append(source)
        warmup_read.PREREAD[("rest", str(IID), "1-MINUTE")] = {"first": 0, "last": 0, "rows": [[0]]}
        warmup_read.PRIMED[("catalog", str(IID))] = at
        warmup_read.TABLE.held[("rest", None)] = {"rows": {"BTCUSDT": {0: "0.0001"}}}
        sources[0]._warming_complete()
        self.assertEqual(seen, [])  # #5323: no instance starts before every instance warming at its T has warmed
        self.assertTrue(warmup_read.PREREAD and warmup_read.PRIMED and warmup_read.TABLE.held)  # the other contract reads them
        with warmup_read.TABLE.lock:  # a failed instance's funding read still running: the node's thread does not wait
            sources[1]._warming_complete()
            self.assertEqual(seen, [{"1-MINUTE": ["bar"]}] * 2)
        for sid in ("R1-BTCUSDT", "R1-ETHUSDT"):
            state = history.STATES[sid]
            self.assertEqual((state["received"], state["delivered"], state["thread"]), ({}, {}, None))
            self.assertEqual(state["expected"], {("backfill", "15-MINUTE"): ["kline"]})
        deadline = time.monotonic() + 5
        while (warmup_read.PREREAD or warmup_read.PRIMED or warmup_read.TABLE.held) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual((warmup_read.PREREAD, warmup_read.PRIMED, warmup_read.TABLE.held), ({}, {}, {}))

    def test_a_late_forget_leaves_a_later_warm_up_s_reads(self):
        """#4153: the forget a completed warm-up queues on POOL can run after a later warm-up of the process primed;
        it then drops nothing, or that warm-up's read at T finds its primed minutes gone and never completes."""
        self.addCleanup(history.clear)
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS

        def setup():
            source = warmup_venue.Warming()
            warmup_venue.Warming._warming_setup(source, "R1-BTCUSDT", IID, at, (("1-MINUTE", 2),), 0, mock.Mock())
            state = history.STATES["R1-BTCUSDT"]
            state.update(requested=True, thread=mock.Mock())
            source._warming_state = lambda: state  # type: ignore[method-assign]
            source._warming_clock = mock.Mock  # type: ignore[method-assign]
            source._warming_begin = lambda: None  # type: ignore[method-assign]
            return source

        with mock.patch.object(warmup_venue.POOL, "submit") as submit:
            setup()._warming_complete()
        (forget, *args), _ = submit.call_args
        history.STATES.clear()
        later = setup()  # the next warm-up primes before the pool runs the forget
        warmup_read.PRIMED[("catalog", str(IID))] = at
        forget(*args)
        self.assertEqual(warmup_read.PRIMED, {("catalog", str(IID)): at})
        history.STATES["R1-BTCUSDT"]["done"] = True
        with warmup_read.TABLE.lock:  # a failed read still holding the funding table does not hold the rest
            later._warming_over(completed=True)
            deadline = time.monotonic() + 5
            while warmup_read.PRIMED and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(warmup_read.PRIMED, {}, "its own forget still drops them")

    def test_a_paper_or_live_warm_up_logs_where_its_contracts_spent_their_time(self):
        """#4186: the runner log shows, per phase, how many contracts reached it and when, and a WARMUP_TIMEOUT names
        the phase each late contract was in, so a refused start is explained by its sealed files."""
        self.addCleanup(history.clear)
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS
        stopped, sources = [], {}
        for sid in ("R1-BTCUSDT", "R1-ETHUSDT"):
            source = warmup_venue.Warming()
            warmup_venue.Warming._warming_setup(source, sid, IID, at, (("1-MINUTE", 2),), 0, mock.Mock())
            state = history.STATES[sid]
            source._warming_state = lambda state=state: state  # type: ignore[method-assign]
            source._warming_clock = lambda: mock.Mock(timestamp_ns=lambda: at + warmup_venue.DEADLINE_NS)  # type: ignore[method-assign]
            source._warming_failed = lambda code, text: stopped.append((code, text))  # type: ignore[method-assign]
            sources[sid] = source
        done = history.STATES["R1-BTCUSDT"]
        done.update(done=True, requested=True, phases={"read_at_t": at + 16 * 10**9, "requested": at + 16 * 10**9,
                                                       "complete": at + 17 * 10**9})
        history.STATES["R1-ETHUSDT"]["thread"] = concurrent.futures.Future()  # still reading at T
        summaries: list[dict] = []
        summary = warmup_log.summary
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(
                warmup_log, "summary", lambda states: summaries.append(summary(states)) or summaries[-1]):
            sources["R1-ETHUSDT"]._warming_late()
        self.assertEqual([code for code, _ in stopped], ["WARMUP_TIMEOUT"])
        self.assertIn("(reading at T)", stopped[0][1])
        timeout, settled = summaries
        shown = out.getvalue().splitlines()  # #5167: plain sentences, no dict, JSON or nanosecond integer
        self.assertEqual([line.split(" (", 1)[0] for line in shown], ["Warm-up phases"] * 2)
        self.assertTrue(all("{" not in line and str(at) not in line for line in shown), shown)
        self.assertIn("T = 2026-01-01 00:07:00 UTC; now 1 complete, 1 reading at T", shown[0])
        self.assertIn("read at T by 1 (min 16 s, median 16 s, p90 16 s, max 16 s)", shown[0])
        self.assertIn("no contract reached prime read, prime requested, prime answered", shown[0])
        self.assertEqual(timeout["now"], {"complete": 1, "reading at T": 1})
        self.assertEqual(timeout["phases"]["read_at_t"], {"contracts": 1, "seconds_after_t": [16.0, 16.0, 16.0, 16.0]})
        self.assertEqual(timeout["phases"]["prime_read"], {"contracts": 0, "seconds_after_t": None})
        self.assertEqual(settled["now"], {"complete": 1, "refused": 1})
        clock = mock.Mock()
        warmup_venue.WarmupActor.on_start(mock.Mock(clock=clock))  # type: ignore[arg-type]
        self.assertEqual([call.args[0] for call in clock.set_timer.call_args_list],
                         ["runner-warmup-lag", "runner-warmup-reads"])
        history.STATES.clear()  # a held Paper start: no instance warms, so no timer that never stops
        warmup_venue.WarmupActor.on_start(mock.Mock(clock=clock))  # type: ignore[arg-type]
        self.assertEqual(clock.set_timer.call_count, 2)

    def test_an_answer_is_the_bars_written_only_with_every_value_and_precision(self):
        """_same compares what to_dict gives without it (#4143): a price written 1.00 and answered 1.0 differs."""
        kind = BarType.from_str(f"{IID}-1-MINUTE-LAST-EXTERNAL")

        def bar(open_="1.00", volume="1.000", ts=NS):
            return Bar(kind, Price.from_str(open_), *(Price.from_str("1.00"),) * 3, Quantity.from_str(volume), ts, ts)

        written = [bar(), bar(ts=2 * NS)]
        for answered in ([bar(), bar(ts=2 * NS)], [bar("1.0"), bar(ts=2 * NS)], [bar(), bar(volume="1.00", ts=2 * NS)],
                         [bar(), bar(ts=3 * NS)], [bar()]):
            self.assertEqual(history._same(answered, written),
                             [one.to_dict() for one in answered] == [one.to_dict() for one in written])

    def test_a_history_binance_lacks_is_refused(self):
        at = 1_767_225_600_000 * NS + 7 * 60_000 * NS
        get, _ = binance(gaps={at // NS - 2 * 60_000})  # the second of the three minutes
        with tempfile.TemporaryDirectory() as root:
            caught = refused(warmup_read.fetch, IID, at, self.DECLARED, (2, 3), Path(root), None, get, error=Refusal)
        self.assertEqual(caught.code, "WARMUP_INSUFFICIENT")
