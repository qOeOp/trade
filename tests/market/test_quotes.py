"""Best bid/ask inferred from aggTrades (market.quotes) and its import into a market directory from the stored
complete aggTrades: the rule, the refusals, one month of a contract imported as one file, and the coverage and
exports that read it."""

from datetime import UTC, date, datetime
from decimal import Decimal
import gc
from pathlib import Path
import random
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from market import aggtrades, coverage, files, instrument, quotes, sources, store, universe
from shared.errors import Refusal
from tests.market.directory import directory, forged, read, seed
from tests.market.exchange import Exchange, day_ms, minutes, serving, two_sided_trades, MINUTE, DAY
from tests.helpers import assert_refused, refused, tempdir

DEC, JAN, FEB, MAR = date(2024, 12, 1), date(2025, 1, 1), date(2025, 2, 1), date(2025, 3, 1)
EIGHT_HOURS = 8 * 3_600_000


def scaled(text: str) -> int:
    """A price as the stored integer (scale 8)."""
    return int(Decimal(text).scaleb(8))


def table(rows: list[tuple]) -> pa.Table:
    """(agg_trade_id, price, transact_time, is_buyer_maker[, raw trade id]) rows as the stored trades the
    derivation reads; the raw trade id defaults to the agg id."""
    raw = pa.array([r[4] if len(r) > 4 else r[0] for r in rows], pa.int64())
    return pa.table({"agg_trade_id": pa.array([r[0] for r in rows], pa.int64()),
                     "price": pa.array([scaled(r[1]) for r in rows], pa.int64()),
                     "first_trade_id": raw, "last_trade_id": raw,
                     "transact_time": pa.array([r[2] for r in rows], pa.int64()), "is_buyer_maker": [r[3] for r in rows]})


def derived(day: pa.Table, tick: Decimal, state: quotes.State, label: str, size: int | None = None
            ) -> tuple[list[tuple], dict]:
    """quotes.derive of `day` read `size` rows a batch, with its rows as (agg_trade_id, ts, bid, ask) tuples."""
    readings: dict = {}
    rows = [row for batch in quotes.derive(day.to_batches(size), tick, state, label, readings)
            for row in zip(*(column.to_pylist() for column in batch.columns), strict=True)]
    return rows, readings


class RuleTests(unittest.TestCase):
    def test_each_side_comes_from_its_own_trades_and_is_carried_forward(self):
        rows, readings = derived(table([(1, "100.00", 1_000, True), (2, "100.02", 1_010, False),
                                              (3, "99.99", 2_000, True)]), Decimal("0.01"), quotes.State(), "t")
        self.assertEqual(rows, [(2, 1_010, scaled("100.00"), scaled("100.02")), (3, 2_000, scaled("99.99"), scaled("100.02"))])
        self.assertEqual(readings, {"trades": 3, "quote_changes": 2, "stale_side_adjustments": 0, "minutes_with_trades": 1,
                                    "trade_gap_max_ms": 990, "trade_gap_p99_ms": 980})

    def test_a_day_is_pushed_by_its_own_increment_when_the_newest_terms_are_coarser(self):
        # Terms observed after a tick change (0.01 to 0.10) must not push an earlier day by the newer tick.
        day = table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False), (3, "100.05", 1_002, True)])
        tick = quotes.increment(day.select(["price"]).to_batches(1), Decimal("0.10"))
        self.assertEqual(tick, Decimal("0.01"))
        rows, _ = derived(day, tick, quotes.State(), "t")
        self.assertEqual((rows[-1][2], rows[-1][3]), (scaled("100.05"), scaled("100.06")))
        # A thin day whose prices share a coarser divisor keeps the terms' increment; no trades keep it too.
        self.assertEqual(quotes.increment(table([(1, "100.05", 1_000, True), (2, "100.10", 1_001, False)]).to_batches(),
                                          Decimal("0.01")), Decimal("0.01"))
        self.assertEqual(quotes.increment(iter(()), Decimal("0.10")), Decimal("0.10"))

    def test_a_day_keeps_its_increment_through_a_few_fills_off_its_grid(self):
        """Fills off the grid (orders resting from before a change, prints off any grid) do not take the day to a finer
        increment (#5357), and never to a multiple of the finer one that no book had."""
        def day(prices: list[str]) -> list[pa.RecordBatch]:
            return [pa.RecordBatch.from_arrays([pa.array([scaled(p) for p in prices], pa.int64())], names=["price"])]

        coarse = [f"{25_173 + i // 10}.{i % 10}" for i in range(1_000)]
        self.assertEqual(quotes.increment(day(coarse + ["25173.88"]), Decimal("0.10")), Decimal("0.10"))
        stale = [f"{25_173 + i // 100}.{i % 100:02}" for i in range(0, 300, 3)]  # a tenth of them on the 0.10 grid
        self.assertEqual(quotes.increment(day(coarse + stale), Decimal("0.10")), Decimal("0.10"))
        cents = [f"{25_300 + i // 100}.{i % 100:02}" for i in range(200)]  # half of them on the 0.02 grid
        self.assertEqual(quotes.increment(day(coarse + cents), Decimal("0.10")), Decimal("0.01"))

    def test_a_stale_side_that_crosses_is_pushed_one_increment_off_the_fresh_side_and_counted(self):
        state = quotes.State()
        rows, readings = derived(table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False),
                                              (3, "100.05", 1_002, True), (4, "99.90", 1_003, False)]),
                                       Decimal("0.01"), state, "t")
        self.assertEqual([(r[2], r[3]) for r in rows], [(scaled("100.00"), scaled("100.01")),
                                                        (scaled("100.05"), scaled("100.06")),
                                                        (scaled("99.89"), scaled("99.90"))])
        self.assertEqual(readings["stale_side_adjustments"], 2)
        self.assertEqual((state.bid, state.ask, state.last_id), (scaled("99.89"), scaled("99.90"), 4))
        crossing = table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False), (3, "100.05", 1_002, True)])
        rows, _ = derived(crossing.slice(0, 2), Decimal("0.000000001"), quotes.State(), "t")
        self.assertEqual(len(rows), 1)  # an increment finer than the stored scale is refused only where it pushes
        self.assertEqual(refused(derived, crossing, Decimal("0.000000001"), quotes.State(), "t",
                                 error=Refusal).code, "SCALE_LOSS")
        # A buyer-taker cross at or below one increment cannot push the stale bid to a positive price: refused, not
        # clamped; one increment higher it pushes as usual.
        low = table([(1, "0.002", 1_000, True), (2, "0.001", 1_001, False)])
        for size in (None, 1):
            caught = refused(derived, low, Decimal("0.002"), quotes.State(), "t", size, error=Refusal)
            self.assertEqual(caught.code, "INCREMENT_TOO_COARSE")
        rows, _ = derived(table([(1, "0.005", 1_000, True), (2, "0.004", 1_001, False)]), Decimal("0.002"),
                          quotes.State(), "t")
        self.assertEqual([(r[2], r[3]) for r in rows], [(scaled("0.002"), scaled("0.004"))])

    def test_the_state_continues_across_days_and_a_sequence_gap_or_time_reversal_refuses(self):
        state = quotes.State()
        derived(table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False)]), Decimal("0.01"), state, "day 1")
        rows, _ = derived(table([(3, "100.01", 90_000_000, False)]), Decimal("0.01"), state, "day 2")
        self.assertEqual(rows, [])  # the same ask again: no change, nothing emitted
        self.assertEqual(refused(derived, table([(5, "100.00", 100_000_000, True)]), Decimal("0.01"), state,
                                 "day 3", error=Refusal).code, "SEQUENCE_GAP")
        self.assertEqual(refused(derived, table([(1, "100.00", 2_000, True), (2, "100.01", 1_000, False)]),
                                 Decimal("0.01"), quotes.State(), "t", error=Refusal).code, "SOURCE_SHAPE")
        # Read whole or batch by batch, a gap refuses before a time reversal and is named where it is within the day.
        both = table([(1, "100.00", 2_000, True), (2, "100.01", 1_000, False), (3, "100.02", 3_000, True),
                      (5, "100.03", 4_000, False)])
        for size in (None, 2, 1):
            caught = refused(derived, both, Decimal("0.01"), quotes.State(), "t", size)
            self.assertEqual((caught.code, "after agg_trade_id 3 comes 5" in str(caught)), ("SEQUENCE_GAP", True))
        caught = refused(derived, table([(9, "100.00", 1_000, True), (11, "100.01", 2_000, False)]), Decimal("0.01"),
                         state, "day 4", 1)
        self.assertIn("after agg_trade_id 9 comes 11", str(caught))

    def test_a_repeated_id_feeds_a_later_distinct_trade_and_any_other_repeat_refuses(self):
        state = quotes.State()
        rows, readings = derived(table([(1, "100.00", 1_000, True, 1), (1, "100.02", 1_200, False, 3),
                                              (2, "99.99", 1_300, True, 4)]), Decimal("0.01"), state, "day 1")
        self.assertEqual(rows, [(1, 1_200, scaled("100.00"), scaled("100.02")),
                                (2, 1_300, scaled("99.99"), scaled("100.02"))])
        self.assertEqual((readings["trades"], state.last_id, state.last_time, state.last_trade), (3, 2, 1_300, 4))
        rows, _ = derived(table([(2, "100.01", 90_000_000, False, 6)]), Decimal("0.01"), state, "day 2")
        self.assertEqual(rows, [(2, 90_000_000, scaled("99.99"), scaled("100.01"))])  # continues across days
        for second in [(1, "100.00", 1_000, True, 1), (1, "100.02", 1_000, False, 3), (1, "100.02", 1_200, False, 1)]:
            with self.subTest(second=second):
                caught = refused(derived, table([(1, "100.00", 1_000, True, 1), second]), Decimal("0.01"),
                                 quotes.State(), "t")
            self.assertEqual(caught.code, "SEQUENCE_GAP")
        caught = refused(derived, table([(2, "100.01", 90_000_000, False, 4)]), Decimal("0.01"), state, "day 3")
        self.assertEqual(caught.code, "SEQUENCE_GAP")  # the carried raw trade id does not advance

    def test_random_days_keep_the_rule_and_split_anywhere_derive_the_same(self):
        # Seeded, bounded property check over random days: contiguous ids, non-decreasing times, either side, prices a
        # few increments apart so the carried side often crosses the fresh one.
        draw = random.Random(20261121)
        for _ in range(200):
            tick = draw.choice((Decimal("0.1"), Decimal("0.01"), Decimal("0.001")))
            step, base = int(tick.scaleb(files.TRADE_SCALE)), draw.randint(1_000, 100_000)
            trades, moment = [], draw.randint(0, 10_000)
            for identity in range(1, draw.randint(1, 120) + 1):
                moment += draw.choice((0, 0, 1, draw.randint(1, 5_000)))
                trades.append((identity, (base + draw.randint(-5, 5)) * step, moment, draw.random() < 0.5))
            day = pa.table({"agg_trade_id": pa.array([t[0] for t in trades], pa.int64()),
                            "price": pa.array([t[1] for t in trades], pa.int64()),
                            "first_trade_id": pa.array([t[0] for t in trades], pa.int64()),
                            "last_trade_id": pa.array([t[0] for t in trades], pa.int64()),
                            "transact_time": pa.array([t[2] for t in trades], pa.int64()),
                            "is_buyer_maker": [t[3] for t in trades]})
            whole = quotes.State()
            rows, readings = derived(day, tick, whole, "t")
            for previous, row in zip([None, *rows], rows, strict=False):
                _, price, moment, maker = trades[row[0] - 1]
                self.assertLess(row[2], row[3])  # never crossed or locked
                self.assertEqual((row[1], row[2] if maker else row[3]), (moment, price))  # the side that traded holds
                self.assertTrue(previous is None or (previous[0] < row[0] and previous[2:] != row[2:]))  # changes only
                carried = previous and (previous[3] if maker else previous[2])
                if carried is not None and carried != (row[3] if maker else row[2]):
                    # the other side moved without trading: it had crossed and is pushed one increment off
                    self.assertTrue(carried <= price if maker else carried >= price)
                    self.assertEqual(row[3] - row[2], step)
            self.assertEqual((readings["trades"], readings["quote_changes"]), (len(trades), len(rows)))
            cut = draw.randint(1, len(trades))
            parted = quotes.State()
            first, _ = derived(day.slice(0, cut), tick, parted, "t")
            second, _ = derived(day.slice(cut), tick, parted, "t") if cut < len(trades) else ([], {})
            self.assertEqual((first + second, parted), (rows, whole))

    def test_a_day_is_derived_in_memory_bounded_by_its_batch(self):
        """A trade's state change costs a few int64s, not Python ints and tuples (over 200 bytes a trade), and a day read
        batch by batch holds one batch's states (a BTCUSDT day held whole took the import past its 3 GB): the rows are
        the same across batch and chunk boundaries."""
        count = 400_000
        draw = np.random.default_rng(20261205)
        makers = draw.random(count) < 0.5
        prices = (1_000 + np.cumsum(draw.integers(-1, 2, count))) * 10_000_000 + np.where(makers, 0, 10_000_000)
        ids = np.arange(1, count + 1, dtype=np.int64)
        day = pa.table({"agg_trade_id": ids, "price": prices.astype(np.int64), "first_trade_id": ids,
                        "last_trade_id": ids, "transact_time": ids * 100, "is_buyer_maker": makers})
        readings: dict = {}
        gc.collect()
        tracemalloc.start()
        try:
            for _ in quotes.derive(day.to_batches(20_000), Decimal("0.1"), quotes.State(), "t", readings):
                pass
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak / count, 20)
        self.assertGreater(readings["quote_changes"], count // 2)
        whole = derived(day.slice(0, 5_000), Decimal("0.1"), quotes.State(), "t")
        with patch.object(quotes, "CHUNK", 7):
            self.assertEqual(derived(day.slice(0, 5_000), Decimal("0.1"), quotes.State(), "t", 333), whole)

    def test_a_chunk_boundary_never_splits_one_millisecond(self):
        """Several states in one millisecond (a trade burst) straddling the writer's chunk size land in one catalog
        file: the catalog refuses files whose closed time intervals touch."""
        from nautilus_trader.model import InstrumentId
        from nautilus_trader.persistence import ParquetDataCatalog
        from market import export
        iid = InstrumentId.from_str("BTCUSDT-PERP.BINANCE")
        unit = 10 ** files.TRADE_SCALE
        rows = [(ts, bid * unit, ask * unit) for ts, bid, ask in (
            (1_000, 100, 101), (1_000, 100, 102), (1_000, 99, 102), (1_001, 99, 103), (1_002, 98, 103),
            (1_002, 98, 104), (1_002, 97, 104))]
        with tempfile.TemporaryDirectory() as temp:
            catalog = ParquetDataCatalog(temp)
            with patch.object(export, "CHUNK", 2):
                written = export.write_quotes(catalog, iid, [rows[:2], rows[2:]], 2, "1000", 3)
            back = catalog.query_quote_ticks([str(iid)])
        self.assertEqual((written, [(q.ts_event // 10**6, str(q.bid_price), str(q.ask_price)) for q in back]),
                         (7, [(ts, f"{bid // unit}.00", f"{ask // unit}.00") for ts, bid, ask in rows]))


def exchange(gap: bool = True, tick: str = "0.01", walk: float = -0.02) -> Exchange:
    """BTCUSDT bars for January 2025 and aggTrades for 2024-12-31 through 2025-02-28, the bid walking `walk` a minute
    (upward, each minute's sell crosses the stale ask); February's first day has an aggTrade id gap when `gap`."""
    found = Exchange(server_time=day_ms(FEB))  # terms observed then: January's last day reads them
    found.contract("BTCUSDT", tick=tick)
    start, end = day_ms(JAN), day_ms(FEB)
    found.klines("monthly", "LAST", "BTCUSDT", "2025-01", minutes(start, end))
    found.klines("monthly", "MARK", "BTCUSDT", "2025-01", minutes(start, end, mark=True))
    found.funding_month("BTCUSDT", "2025-01", [(at + 3, "0.0001") for at in range(start, end, EIGHT_HOURS)])
    identity = 1
    origin = day_ms(date(2024, 12, 31))
    for at in range(origin, day_ms(MAR), DAY):
        rows = two_sided_trades(at, at + DAY, identity, base=2000.0 + walk * ((at - origin) // MINUTE), step=walk)
        identity += len(rows)
        if gap and at == day_ms(FEB):
            rows = rows[:10] + rows[11:]  # one aggTrade missing
        found.aggtrades("BTCUSDT", datetime.fromtimestamp(at / 1000, UTC).date().isoformat(), rows)
    return found


class ImportQuotesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.market = cls.profile = directory(cls.addClassCleanup)
        cls.cache = tempdir(cls.addClassCleanup, prefix="market-cache-")
        cls.exchange = exchange()
        with serving(cls.exchange):
            cls.bars = store.import_month(cls.market, JAN, cls.cache, 1, ["BTCUSDT"], log=lambda line: None)
            cls.trades = aggtrades.import_month(cls.market, JAN, cls.cache, ["BTCUSDT"], log=lambda line: None)
            cls.result = quotes.import_quotes(cls.market, JAN, cls.cache, ["BTCUSDT"], log=lambda line: None)
        # February's members: January's last day waits for them.
        forged(cls.market, "universe_month", FEB, rows={"universe_rule": [universe.RULE], "month": [FEB],
                                                        "symbol": ["BTCUSDT"]})

    def test_one_month_of_a_contracts_quotes_is_one_file(self):
        self.assertEqual(self.result["rows"], 31 * 1440 * 2)  # two states a minute
        readings = self.result["per_symbol"]["BTCUSDT"]
        self.assertEqual((readings["trades"], readings["stale_side_adjustments"], readings["eve"]), (31 * 2880, 0, True))
        self.assertEqual(readings["minutes_with_trades"], 31 * 1440)
        stored = read(self.market, "quote")
        first = [tuple(row.values()) for row in stored.select(["ts", "agg_trade_id", "bid", "ask"]).slice(0, 2).to_pylist()]
        market = files.open_market(self.market, "reader")
        self.assertEqual([(entry.relative, entry.start_ms, entry.end_ms) for entry in files.entries(market, "quote")],
                         [("quote/2025-01/BTCUSDT.parquet", day_ms(JAN), day_ms(FEB))])
        self.assertEqual(stored.num_rows, self.result["rows"])
        eve_trades = 2880
        bid = round(2000.0 - 0.02 * 1440, 2)  # the walk continues from the eve: no stale side, no adjustment
        self.assertEqual(first, [(day_ms(JAN) + 100, eve_trades + 1, round(bid * 10**8), round((bid + 0.03) * 10**8)),
                                 (day_ms(JAN) + 200, eve_trades + 2, round(bid * 10**8), round((bid + 0.01) * 10**8))])

    def test_coverage_gives_the_contracts_quote_months_bounds_and_uncovered_parts(self):
        start, end = day_ms(date(2024, 12, 31)), day_ms(FEB) + DAY
        found = coverage.diagnose_coverage(self.profile, None, ["BTCUSDT"], "2024-12-31T00:00:00Z",
                                           "2025-02-02T00:00:00Z", None)
        latest = max(read(self.market, "quote").column("ts").to_pylist())
        self.assertEqual(found["coverage"][0]["quotes"],
                         {"months": [{"month": "2025-01", "rows": self.result["rows"]}],
                          "first_ms": day_ms(JAN) + 100, "last_ms": latest,
                          "uncovered_intervals_ms": [[start, day_ms(JAN)], [day_ms(FEB), end]]})

    def test_a_month_imports_once_and_a_sequence_gap_stores_nothing(self):
        def held():
            return sorted(path.relative_to(self.market["root"]).as_posix()
                          for path in Path(self.market["root"]).rglob("*.parquet"))
        before = held()
        with serving(self.exchange):
            assert_refused(self, "MONTH_EXISTS", quotes.import_quotes, self.market, JAN, self.cache, ["BTCUSDT"],
                           log=lambda _: None)
            assert_refused(self, "UNIVERSE_UNKNOWN", quotes.import_quotes, self.market, MAR, self.cache, None,
                           log=lambda _: None)
            assert_refused(self, "SEQUENCE_GAP", aggtrades.import_month, self.market, FEB, self.cache, ["BTCUSDT"],
                           log=lambda _: None)
            refused = assert_refused(self, "TRADES_NOT_HELD", quotes.import_quotes, self.market, FEB, self.cache,
                                     ["BTCUSDT"],
                                     log=lambda _: None)  # no aggTrades of the month: nothing to infer from
            self.assertIn("the market holds no 2025-02 aggTrades", refused.message)
        self.assertEqual(held(), before)

    def test_an_export_writes_the_stored_quotes_with_the_max_quantity_as_size(self):
        from nautilus_trader.persistence import ParquetDataCatalog
        from market import export
        start_ns, end_ns = day_ms(JAN) * 10**6, (day_ms(JAN) + 2 * DAY) * 10**6  # the first two days
        with tempfile.TemporaryDirectory() as temp:
            made = export.export_catalogs(self.profile, None, ["BTCUSDT"], start_ns, end_ns, fresh=True, root=Path(temp))
            piece = made["receipts"]["BTCUSDT"]["pieces"][0]
            catalog = ParquetDataCatalog(str(Path(made["root"]) / "BTCUSDT"))
            quotes = catalog.query_quote_ticks([piece["instrument_id"]])
            self.assertEqual((piece["counts"]["quote"], len(quotes), piece["quote_size"]), (2 * 2880, 2 * 2880, "1000"))
            first = quotes[0]
            self.assertEqual((first.ts_event, str(first.bid_size), str(first.ask_size)), (start_ns + 100 * 10**6, "1000.000", "1000.000"))
            self.assertEqual(first.ask_price.as_decimal() - first.bid_price.as_decimal(), Decimal("0.03"))  # the eve's carried ask
            self.assertTrue(all(q.bid_price < q.ask_price for q in quotes[:1000]))

    def test_bars_export_never_reads_quotes_and_preserves_the_consumed_event_stream(self):
        from engine.run import market_events
        from engine.load import read_market
        from market import export
        start_ns, end_ns = day_ms(JAN) * 10**6, (day_ms(JAN) + 2 * DAY) * 10**6
        market_day = files.latest_market_day(files.open_market(self.profile, "reader"))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job = {"profile": self.profile, "market_day": market_day, "symbol": "BTCUSDT", "start_ns": start_ns,
                   "end_ns": end_ns, "path": str(root / "bars" / "BTCUSDT"),
                   "include_quotes": False}
            with patch.object(export, "quote_rows", side_effect=AssertionError("bars must not read quote rows")):
                without = export.export_episode(job)
            with_quotes = export.export_episode({**job, "path": str(root / "quotes" / "BTCUSDT"),
                                                  "include_quotes": True})
            self.assertEqual(without["pieces"][0]["counts"]["quote"], 0)
            self.assertEqual(with_quotes["pieces"][0]["counts"]["quote"], 5760)
            # #5183: inferred terms hold no max_quantity, each quote's size: the stored quotes are refused, never
            # dropped without a word (the run then read QUOTES_MISSING) or given an assumed size
            inferred = {**instrument.terms(files.open_market(self.profile, "reader"), market_day, "BTCUSDT"),
                        "terms_source": "inferred", "max_quantity": None}
            with patch.object(export.instrument, "terms", return_value=inferred):
                caught = assert_refused(self, "QUOTE_SIZE_UNKNOWN", export.export_episode,
                                        {**job, "path": str(root / "inferred" / "BTCUSDT"), "include_quotes": True})
            self.assertIn("BTCUSDT-PERP.BINANCE", caught.message)
            self.assertFalse((root / "bars" / "BTCUSDT" / "data" / "quotes").exists())
            streams = []
            for name in ("bars", "quotes"):
                rows = read_market(root / name, ["BTCUSDT"], market_day, start_ns, end_ns)
                streams.append([(type(e).__name__, e.ts_event, e.ts_init, str(e))
                                for e in market_events(rows, start_ns, end_ns)])
            self.assertEqual(streams[0], streams[1])

    def test_cached_exports_keep_bars_and_quote_content_separate(self):
        from market import export
        start_ns, end_ns = day_ms(JAN) * 10**6, (day_ms(JAN) + DAY) * 10**6
        with tempfile.TemporaryDirectory() as temp:
            args = (self.profile, None, ["BTCUSDT"], start_ns, end_ns)
            bars = export.export_catalogs(*args, root=Path(temp), include_quotes=False)
            quoted = export.export_catalogs(*args, root=Path(temp), include_quotes=True)
            self.assertNotEqual(bars["root"], quoted["root"])
            self.assertEqual((bars["receipts"]["BTCUSDT"]["pieces"][0]["counts"]["quote"],
                              quoted["receipts"]["BTCUSDT"]["pieces"][0]["counts"]["quote"]), (0, 2880))
            self.assertEqual(export.export_catalogs(*args, root=Path(temp), include_quotes=False)["cached"], 1)
            self.assertEqual(export.export_catalogs(*args, root=Path(temp), include_quotes=True)["cached"], 1)



class EveTests(unittest.TestCase):
    def test_the_day_before_reads_the_same_from_the_month_befores_file_as_from_its_archive(self):
        """February's quotes carry January's last day in: from January's stored aggTrades when the market holds
        them, else from the archive, the same bytes either way."""
        cache = tempdir(self.addCleanup, prefix="market-cache-")
        made = {}
        with serving(exchange(gap=False)):
            for months in ((JAN, FEB), (FEB,)):
                profile = directory(self.addCleanup)
                store.import_month(profile, JAN, cache, 1, ["BTCUSDT"], log=lambda _: None)
                for month in months:
                    aggtrades.import_month(profile, month, cache, ["BTCUSDT"], log=lambda _: None)
                with patch.object(sources, "fetch_archive", wraps=sources.fetch_archive) as fetched:
                    found = quotes.import_quotes(profile, FEB, cache, ["BTCUSDT"], log=lambda _: None)
                held = Path(profile["root"]) / "quote" / "2025-02" / "BTCUSDT.parquet"
                made[months] = (held.read_bytes(), found["per_symbol"]["BTCUSDT"]["eve"], fetched.call_count)
        self.assertEqual(made[(JAN, FEB)][1:], (True, 0))  # January's file: no archive read
        self.assertEqual(made[(FEB,)][1:], (True, 1))  # the eve's archive
        self.assertEqual(made[(JAN, FEB)][0], made[(FEB,)][0])

    def test_a_month_is_pushed_by_its_own_increment_when_the_newest_terms_are_coarser(self):
        """Terms observed after a tick change (0.10) and trades at 0.01: each pushed stale ask sits 0.01 above the bid,
        the eve's (read from its archive) included."""
        cache = tempdir(self.addCleanup, prefix="market-cache-")
        profile = directory(self.addCleanup)
        with serving(exchange(gap=False, tick="0.10", walk=0.02)):
            store.import_month(profile, JAN, cache, 1, ["BTCUSDT"], log=lambda _: None)
            aggtrades.import_month(profile, JAN, cache, ["BTCUSDT"], log=lambda _: None)
            found = quotes.import_quotes(profile, JAN, cache, ["BTCUSDT"], log=lambda _: None)
        stored = read(profile, "quote")
        self.assertGreater(found["per_symbol"]["BTCUSDT"]["stale_side_adjustments"], 0)
        self.assertEqual(max(pc.subtract(stored.column("ask"), stored.column("bid")).to_pylist()), scaled("0.01"))


class PrecheckTests(unittest.TestCase):
    """The month-existence precheck: half-open month bounds, and only the requested symbols refuse."""
    BAR = ("symbol", "price_type", "ts_open", "open", "high", "low", "close", "volume")

    def precheck(self, profile, symbols):
        """The import's outcome when its precheck passes it on to reading the trades, or its refusal."""
        with patch.object(store, "contract_files", side_effect=RuntimeError("precheck passed")), \
                tempfile.TemporaryDirectory() as cache:
            try:
                quotes.import_quotes(profile, JAN, Path(cache), symbols, log=lambda _: None)
            except Refusal as exc:
                return exc.as_dict()
            except RuntimeError as exc:
                return str(exc)
        self.fail("the import ran without its trades")

    def test_half_open_bounds_and_unrequested_symbols(self):
        profile = directory(self.addCleanup)
        forged(profile, table="bar", month=JAN, rows=dict(zip(self.BAR, [["BTCUSDT"], ["LAST"], [day_ms(JAN)], [1], [1], [1], [1], [1]], strict=True)))
        seed(profile, month="2025-01", through="2025-02-01", bars={}, terms=[
            (symbol, {"price_increment": "0.01", "size_increment": "0.001"}) for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT")])
        for symbol, month, at, identity in (("BTCUSDT", DEC, day_ms(JAN) - 1, 1), ("BTCUSDT", FEB, day_ms(FEB), 2),
                                            ("ETHUSDT", JAN, day_ms(JAN) + 1, 3), ("SOLUSDT", JAN, day_ms(JAN), 4)):
            forged(profile, table="quote", month=month, symbol=symbol,
                   rows={"symbol": [symbol], "ts": [at], "agg_trade_id": [identity], "bid": [100], "ask": [101]})
        forged(profile, table="agg_trade", month=JAN, symbol="BTCUSDT",
               rows={"symbol": ["BTCUSDT"], "transact_time": [day_ms(JAN)], "agg_trade_id": [1], "price": [100],
                     "quantity": [1], "first_trade_id": [1], "last_trade_id": [1], "is_buyer_maker": [True]})
        self.assertEqual(self.precheck(profile, ["BTCUSDT"]), "precheck passed")
        refused = self.precheck(profile, ["SOLUSDT", "ETHUSDT", "BTCUSDT"])
        self.assertEqual(refused["code"], "MONTH_EXISTS")
        self.assertEqual(refused["message"], "the market already holds 2025-01 quotes of ['ETHUSDT', 'SOLUSDT']")
        self.assertEqual(refused["missing"], ["2025-01"])


class ExportWorkersTests(unittest.TestCase):
    def test_the_export_reads_with_no_more_processes_than_the_cpus_its_cgroup_allows(self):
        from market import export
        with tempfile.TemporaryDirectory() as temp, patch.object(export.os, "process_cpu_count", return_value=16):
            limit = Path(temp) / "cpu.max"
            with patch.object(export, "CPU_LIMIT", limit):
                found = {}
                for given in ("100000 100000", "150000 100000", "50000 100000", "800000 100000", "max 100000", None):
                    if given is None:
                        limit.unlink()
                    else:
                        limit.write_text(given + "\n")
                    found[given] = export.usable_cpus()
        # docker run --cpus 1 (the Live comparison container) gives one process; a workstation keeps its cores.
        self.assertEqual(found, {"100000 100000": 1, "150000 100000": 1, "50000 100000": 1, "800000 100000": 8,
                                 "max 100000": 16, None: 16})
