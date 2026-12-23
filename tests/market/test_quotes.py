"""Best bid/ask inferred from aggTrades (market.quotes): the rule, the refusals, and the states an export infers from
the stored complete aggTrades at use, with the coverage that names their months."""

from datetime import UTC, date, datetime
from decimal import Decimal
import gc
import os
from pathlib import Path
import random
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa

from market import coverage, files, instrument, quotes, schema, store, tradeimport, universe
from shared.errors import Refusal
from tests.market.directory import directory, forged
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
            ) -> list[tuple]:
    """quotes.derive of `day` read `size` rows a batch, with its rows as (agg_trade_id, ts, bid, ask) tuples."""
    return [row for batch in quotes.derive(day.to_batches(size), tick, state, label)
            for row in zip(*(column.to_pylist() for column in batch.columns), strict=True)]


class RuleTests(unittest.TestCase):
    def test_each_side_comes_from_its_own_trades_and_is_carried_forward(self):
        rows = derived(table([(1, "100.00", 1_000, True), (2, "100.02", 1_010, False),
                                              (3, "99.99", 2_000, True)]), Decimal("0.01"), quotes.State(), "t")
        self.assertEqual(rows, [(2, 1_010, scaled("100.00"), scaled("100.02")), (3, 2_000, scaled("99.99"), scaled("100.02"))])

    def test_a_day_is_pushed_by_its_own_increment_when_the_newest_terms_are_coarser(self):
        # Terms observed after a tick change (0.01 to 0.10) must not push an earlier day by the newer tick.
        day = table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False), (3, "100.05", 1_002, True)])
        tick = quotes.increment(day.select(["price"]).to_batches(1), Decimal("0.10"))
        self.assertEqual(tick, Decimal("0.01"))
        rows = derived(day, tick, quotes.State(), "t")
        self.assertEqual((rows[-1][2], rows[-1][3]), (scaled("100.05"), scaled("100.06")))
        # A thin day whose prices share a coarser divisor keeps the terms' increment; no trades keep it too.
        self.assertEqual(quotes.increment(table([(1, "100.05", 1_000, True), (2, "100.10", 1_001, False)]).to_batches(),
                                          Decimal("0.01")), Decimal("0.01"))
        self.assertEqual(quotes.increment(iter(()), Decimal("0.10")), Decimal("0.10"))
        # Up to a tenth of fills off the grid keep it (#5357), and a finer day never gets a 2x one no book had.
        coarse = [scaled(f"{25_173 + i // 10}.{i % 10}") for i in range(1_000)]
        for off, tick in (([scaled("25173.88")] * 100, "0.10"), ([scaled(f"253.{i:02}") for i in range(100)] * 2, "0.01")):
            batch = pa.RecordBatch.from_arrays([pa.array(coarse + off, pa.int64())], names=["price"])
            self.assertEqual(quotes.increment([batch], Decimal("0.10")), Decimal(tick))

    def test_a_stale_side_that_crosses_is_pushed_one_increment_off_the_fresh_side(self):
        state = quotes.State()
        rows = derived(table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False),
                                              (3, "100.05", 1_002, True), (4, "99.90", 1_003, False)]),
                                       Decimal("0.01"), state, "t")
        self.assertEqual([(r[2], r[3]) for r in rows], [(scaled("100.00"), scaled("100.01")),
                                                        (scaled("100.05"), scaled("100.06")),
                                                        (scaled("99.89"), scaled("99.90"))])
        self.assertEqual((state.bid, state.ask, state.last_id), (scaled("99.89"), scaled("99.90"), 4))
        crossing = table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False), (3, "100.05", 1_002, True)])
        rows = derived(crossing.slice(0, 2), Decimal("0.000000001"), quotes.State(), "t")
        self.assertEqual(len(rows), 1)  # an increment finer than the stored scale is refused only where it pushes
        self.assertEqual(refused(derived, crossing, Decimal("0.000000001"), quotes.State(), "t",
                                 error=Refusal).code, "SCALE_LOSS")
        # A buyer-taker cross at or below one increment cannot push the stale bid to a positive price: refused, not
        # clamped; one increment higher it pushes as usual.
        low = table([(1, "0.002", 1_000, True), (2, "0.001", 1_001, False)])
        for size in (None, 1):
            caught = refused(derived, low, Decimal("0.002"), quotes.State(), "t", size, error=Refusal)
            self.assertEqual(caught.code, "INCREMENT_TOO_COARSE")
        rows = derived(table([(1, "0.005", 1_000, True), (2, "0.004", 1_001, False)]), Decimal("0.002"),
                          quotes.State(), "t")
        self.assertEqual([(r[2], r[3]) for r in rows], [(scaled("0.002"), scaled("0.004"))])

    def test_the_state_continues_across_days_and_a_sequence_gap_or_time_reversal_refuses(self):
        state = quotes.State()
        derived(table([(1, "100.00", 1_000, True), (2, "100.01", 1_001, False)]), Decimal("0.01"), state, "day 1")
        rows = derived(table([(3, "100.01", 90_000_000, False)]), Decimal("0.01"), state, "day 2")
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
        rows = derived(table([(1, "100.00", 1_000, True, 1), (1, "100.02", 1_200, False, 3),
                                              (2, "99.99", 1_300, True, 4)]), Decimal("0.01"), state, "day 1")
        self.assertEqual(rows, [(1, 1_200, scaled("100.00"), scaled("100.02")),
                                (2, 1_300, scaled("99.99"), scaled("100.02"))])
        self.assertEqual((state.last_id, state.last_time, state.last_trade), (2, 1_300, 4))
        rows = derived(table([(2, "100.01", 90_000_000, False, 6)]), Decimal("0.01"), state, "day 2")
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
            step, base = int(tick.scaleb(schema.TRADE_SCALE)), draw.randint(1_000, 100_000)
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
            rows = derived(day, tick, whole, "t")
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
            cut = draw.randint(1, len(trades))
            parted = quotes.State()
            first = derived(day.slice(0, cut), tick, parted, "t")
            second = derived(day.slice(cut), tick, parted, "t") if cut < len(trades) else []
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
        changes = 0
        gc.collect()
        tracemalloc.start()
        try:
            for found in quotes.derive(day.to_batches(20_000), Decimal("0.1"), quotes.State(), "t"):
                changes += found.num_rows
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak / count, 20)
        self.assertGreater(changes, count // 2)
        whole = derived(day.slice(0, 5_000), Decimal("0.1"), quotes.State(), "t")
        with patch.object(quotes, "CHUNK", 7):
            self.assertEqual(derived(day.slice(0, 5_000), Decimal("0.1"), quotes.State(), "t", 333), whole)

    def test_a_chunk_boundary_never_splits_one_millisecond(self):
        """Several states in one millisecond (a trade burst) straddling the writer's chunk size land in one catalog
        file: the catalog refuses files whose closed time intervals touch."""
        from nautilus_trader.model import InstrumentId
        from nautilus_trader.persistence import ParquetDataCatalog
        from market import writers
        iid = InstrumentId.from_str("BTCUSDT-PERP.BINANCE")
        unit = 10 ** schema.TRADE_SCALE
        rows = [(ts, bid * unit, ask * unit) for ts, bid, ask in (
            (1_000, 100, 101), (1_000, 100, 102), (1_000, 99, 102), (1_001, 99, 103), (1_002, 98, 103),
            (1_002, 98, 104), (1_002, 97, 104))]
        with tempfile.TemporaryDirectory() as temp:
            catalog = ParquetDataCatalog(temp)
            with patch.object(writers, "CHUNK", 2):
                written = writers.write_quotes(catalog, iid, [rows[:2], rows[2:]], 2, "1000", 3)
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


def eve_file(profile: dict, walk: float = -0.02) -> None:
    """The stored aggTrades of December 2024 as they hold its last day, the one `exchange` serves."""
    origin = day_ms(date(2024, 12, 31))
    rows = two_sided_trades(origin, origin + DAY, 1, base=2000.0, step=walk)
    forged(profile, "agg_trade", DEC, "BTCUSDT", {
        "symbol": ["BTCUSDT"] * len(rows), "transact_time": [row[5] for row in rows],
        "agg_trade_id": [row[0] for row in rows], "price": [scaled(row[1]) for row in rows],
        "quantity": [scaled(row[2]) for row in rows], "first_trade_id": [row[3] for row in rows],
        "last_trade_id": [row[4] for row in rows], "is_buyer_maker": [row[6] for row in rows]})


def january(cleanup, cache: Path, eve: bool = True, **trades) -> dict:
    """A market of January 2025's bars and aggTrades (and December's last day's, with `eve`), February's members
    forged: January's last day waits for them."""
    profile = directory(cleanup)
    with serving(exchange(gap=False, **trades)):
        store.import_month(profile, JAN, cache, 1, ["BTCUSDT"], log=lambda line: None)
        if eve:
            eve_file(profile, trades.get("walk", -0.02))
        tradeimport.import_month(profile, JAN, cache, ["BTCUSDT"], log=lambda line: None)
    forged(profile, "universe_month", FEB, rows={"universe_rule": [universe.RULE], "month": [FEB],
                                                 "symbol": ["BTCUSDT"]})
    return profile


def states(profile: dict, low: int = day_ms(JAN), stop: int = day_ms(FEB), tick: str = "0.01") -> np.ndarray:
    """quotes.states of BTCUSDT in [low, stop) at the latest market day, as one (ts, bid, ask) array."""
    market = files.open_market(profile, "reader")
    found = list(quotes.states(market, files.latest_market_day(market), "BTCUSDT", Decimal(tick), low, stop))
    return np.concatenate(found) if found else np.empty((0, 3), np.int64)


class ExportQuotesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = tempdir(cls.addClassCleanup, prefix="market-cache-")
        cls.market = cls.profile = january(cls.addClassCleanup, cls.cache)
        cls.states = states(cls.profile)

    def test_a_months_quotes_are_inferred_at_use_carried_in_by_the_day_before(self):
        self.assertEqual(len(self.states), 31 * 1440 * 2)  # two states a minute
        bid = round(2000.0 - 0.02 * 1440, 2)  # the walk continues from the eve: no stale side, no adjustment
        self.assertEqual(self.states[:2].tolist(),
                         [[day_ms(JAN) + 100, round(bid * 10**8), round((bid + 0.03) * 10**8)],
                          [day_ms(JAN) + 200, round(bid * 10**8), round((bid + 0.01) * 10**8)]])
        self.assertFalse((Path(self.profile["root"]) / "quote").exists())  # nothing stored

    def test_a_window_inside_a_month_reads_the_states_the_month_gives(self):
        low, stop = day_ms(JAN) + 5 * DAY + 7 * MINUTE, day_ms(JAN) + 9 * DAY
        kept = self.states[(self.states[:, 0] >= low) & (self.states[:, 0] < stop)]
        self.assertEqual(states(self.profile, low, stop).tolist(), kept.tolist())
        self.assertEqual(len(states(self.profile, day_ms(FEB), day_ms(MAR))), 0)  # no aggTrades of February

    def test_without_the_day_before_the_month_starts_cold(self):
        cold = states(january(self.addCleanup, self.cache, eve=False))
        self.assertEqual(cold[0].tolist()[0], day_ms(JAN) + 200)  # the first time both sides have traded
        self.assertEqual(cold.tolist(), self.states[len(self.states) - len(cold):].tolist())

    def test_coverage_gives_the_quote_months_of_the_stored_trades(self):
        start, end = day_ms(date(2024, 12, 31)), day_ms(FEB) + DAY
        found = coverage.diagnose_coverage(self.profile, None, ["BTCUSDT"], "2024-12-31T00:00:00Z",
                                           "2025-02-02T00:00:00Z", None)["coverage"][0]
        self.assertEqual(found["quotes"], {"rule": quotes.RULE, "months": [{"month": "2024-12"}, {"month": "2025-01"}],
                                           "uncovered_intervals_ms": [[day_ms(FEB), end]]})
        self.assertEqual([item["month"] for item in found["trades"]["months"]], ["2024-12", "2025-01"])
        self.assertEqual(found["trades"]["first_ms"], start + 100)

    def test_an_export_writes_the_inferred_quotes_with_the_max_quantity_as_size(self):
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
            # #5183: inferred terms hold no max_quantity, each quote's size: the inferred quotes are refused, never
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

    def test_a_month_is_pushed_by_its_own_increment_when_the_newest_terms_are_coarser(self):
        """Terms observed after a tick change (0.10) and trades at 0.01: each pushed stale ask sits 0.01 above the
        bid."""
        cache = tempdir(self.addCleanup, prefix="market-cache-")  # another exchange's archives
        found = states(january(self.addCleanup, cache, tick="0.10", walk=0.02), tick="0.10")
        self.assertEqual(int(np.max(found[:, 2] - found[:, 1])), scaled("0.01"))
        self.assertTrue(np.any(found[1:, 2] - found[1:, 1] == scaled("0.01")))


class ExportWorkersTests(unittest.TestCase):
    def test_the_export_reads_with_no_more_processes_than_its_cgroup_cpus_and_memory_allow(self):
        from market import export
        gib = 2**30
        cases = {("100000 100000", None): 1, ("150000 100000", None): 1, ("50000 100000", None): 1,
                 ("800000 100000", None): 4, ("max 100000", None): 4, (None, None): 4,
                 (None, str(4 * gib)): 1, (None, str(gib)): 1, (None, str(8 * gib)): 3, (None, str(16 * gib)): 4,
                 (None, "max"): 4, ("200000 100000", str(16 * gib)): 2}
        found = {}
        with tempfile.TemporaryDirectory() as temp, patch.object(export.os, "process_cpu_count", return_value=16), \
                patch.object(export, "CPU_LIMIT", Path(temp) / "cpu.max"), \
                patch.object(export, "MEMORY_LIMIT", Path(temp) / "memory.max"):
            for given in cases:
                for path, text in zip((export.CPU_LIMIT, export.MEMORY_LIMIT), given, strict=True):
                    path.unlink(missing_ok=True)
                    if text is not None:
                        path.write_text(text + "\n")
                found[given] = export.usable_workers()
        # docker run --cpus 1 (the Live comparison container) gives one process, and so does the MCP service's 4 GiB
        # on a 3-year pool window (four were OOM-killed, #5943); a workstation keeps MOST_WORKERS.
        self.assertEqual(found, cases)

    def test_a_worker_starts_with_one_thread_per_library_and_the_caller_keeps_its_own_setting(self):
        from market import export
        with patch.dict(os.environ, {"OMP_NUM_THREADS": "7"}):
            os.environ.pop("OPENBLAS_NUM_THREADS", None)
            with export.worker_pool(1) as pool:
                with export.worker_pool(1):  # a line history's other export, ending first, takes nothing from this one
                    pass
                # Read where the libraries read them, in the spawned process: 16 threads each met the MCP service's
                # process limit and broke the pool (#6054).
                inside = dict(zip(export.WORKER_THREADS, pool.map(os.getenv, export.WORKER_THREADS), strict=True))
            after = {name: os.environ.get(name) for name in export.WORKER_THREADS}
        self.assertEqual(inside, {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "ARROW_IO_THREADS": "1"})
        self.assertEqual(after, {"OPENBLAS_NUM_THREADS": None, "OMP_NUM_THREADS": "7", "ARROW_IO_THREADS": None})
