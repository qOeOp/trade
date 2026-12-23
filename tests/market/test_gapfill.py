"""A break in a day's aggTrades filled from the raw trades archive (market.gapfill): the import that accepts or
refuses the fill, and the quote and trade-tick reads across it. Throwaway market directories and caches; no active
market or real network."""

from datetime import UTC, date, datetime
from decimal import Decimal
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa

from market import aggtrades, export, files, gapfill, quotes, schema, sources, tradeimport
from shared.errors import Refusal
from tests.market.directory import forged, read
from tests.market.exchange import day_ms, trades_csv, zipped
from tests.market.test_aggtrades import JAN, START, archive, bars_market
from tests.helpers import refused


GAP = date(2025, 1, 15)


def raw_archive(root, day: str, rows, symbol='BTCUSDT'):
    key = sources.trades_key(symbol, day)
    target = Path(root) / key
    target.parent.mkdir(parents=True, exist_ok=True)
    body = zipped(Path(key).name.removesuffix('.zip') + '.csv', trades_csv(rows))
    target.write_bytes(body)
    target.with_name(target.name + '.CHECKSUM').write_text(hashlib.sha256(body).hexdigest() + '  archive.zip\n')
    return target


def plain_day(at: int, a: int, t: int):
    """Four aggregates of two trades each (agg ids from `a`, trade ids from `t`) and their raw trades."""
    aggs, raw = [], []
    for i in range(4):
        price, maker = ('100.00', True) if i % 2 == 0 else ('100.01', False)
        aggs.append((a + i, price, '0.002', t + 2 * i, t + 2 * i + 1, at + 10 + i, maker))
        raw += [(t + 2 * i, price, '0.001', at + 10 + i, maker), (t + 2 * i + 1, price, '0.001', at + 10 + i, maker)]
    return aggs, raw, a + 4, t + 8


def gap_day(at: int, a: int, t: int):
    """Aggregates a..a+8 without a+4 and a+5: a+1 a single trade the raw archive lacks (off the market), a+3 the
    chain-broken aggregate before the break (trade t+5 lies in no aggregate), the trades t+7..t+10 of the missing
    aggregates in the raw archive only. The fill: t+5 and t+7..t+10."""
    aggs = [(a, '100.00', '0.002', t, t + 1, at + 10, True),
            (a + 1, '150.00', '0.001', t + 2, t + 2, at + 11, False),
            (a + 2, '100.01', '0.002', t + 3, t + 4, at + 12, False),
            (a + 3, '100.00', '0.001', t + 6, t + 6, at + 13, True),
            (a + 6, '100.03', '0.002', t + 11, t + 12, at + 16, False),
            (a + 7, '100.01', '0.002', t + 13, t + 14, at + 17, True),
            (a + 8, '100.02', '0.002', t + 15, t + 16, at + 18, False)]
    raw = [(t, '100.00', '0.001', at + 10, True), (t + 1, '100.00', '0.001', at + 10, True),
           (t + 3, '100.01', '0.001', at + 12, False), (t + 4, '100.01', '0.001', at + 12, False),
           (t + 5, '99.99', '0.001', at + 12, True), (t + 6, '100.00', '0.001', at + 13, True),
           (t + 7, '100.01', '0.001', at + 14, True), (t + 8, '100.02', '0.001', at + 14, False),
           (t + 9, '100.02', '0.001', at + 15, True), (t + 10, '100.03', '0.001', at + 15, False),
           (t + 11, '100.03', '0.001', at + 16, False), (t + 12, '100.03', '0.001', at + 16, False),
           (t + 13, '100.01', '0.001', at + 17, True), (t + 14, '100.01', '0.001', at + 17, True),
           (t + 15, '100.02', '0.001', at + 18, False), (t + 16, '100.02', '0.001', at + 18, False)]
    return aggs, raw, a + 9, t + 17


def month_cache(cache: Path, raw_change=None, gap: bool = True) -> tuple[int, int]:
    """BTCUSDT's aggTrades from the eve through January, GAP with a break (`gap`), and GAP's raw trades (changed by
    `raw_change(raw, a, t)` when given): GAP's first agg and trade id."""
    a, t = 1, 1
    first = (0, 0)
    for moment in range(START - sources.DAY, day_ms(date(2025, 2, 1)), sources.DAY):
        day = datetime.fromtimestamp(moment / 1000, UTC).date()
        if day == GAP and gap:
            first = a, t
            aggs, raw, a, t = gap_day(moment, a, t)
            raw_archive(cache, day.isoformat(), raw if raw_change is None else raw_change(raw, *first))
        else:
            aggs, _, a, t = plain_day(moment, a, t)
        archive(cache, day.isoformat(), aggs)
    return first


def quiet(_):
    pass


class GapFillImportTests(unittest.TestCase):
    def setUp(self):
        offline = patch.object(sources, '_get', side_effect=AssertionError('network access in a cached test'))
        offline.start()
        self.addCleanup(offline.stop)
        self.temp = tempfile.TemporaryDirectory(prefix='gapfill-test-')
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name) / 'cache'

    def test_a_filled_month_imports_and_places_its_fill_file_before_its_agg_trade_file(self):
        a, t = month_cache(self.cache)
        profile = bars_market(self.addCleanup)
        placed = []
        real = files.place

        def place(market, written):
            items = list(written)
            placed.append([item.relative for item in items])
            real(market, items)

        with patch.object(files, 'place', place):
            found = tradeimport.import_month(profile, JAN, self.cache, ['BTCUSDT'], log=quiet)
        self.assertEqual(placed, [['agg_trade_fill/2025-01/BTCUSDT.parquet', 'agg_trade/2025-01/BTCUSDT.parquet']])
        filled = found['per_symbol']['BTCUSDT']['filled']
        self.assertEqual(filled, {GAP.isoformat(): {
            'breaks': [[a + 3, a + 6]], 'fill_rows': 5, 'omitted_rows': 0, 'absent_run_inside': 0, 'absent_run_elsewhere': 1,
            'quote_changes': filled[GAP.isoformat()]['quote_changes'], 'timestamp_differences': 0,
            'excluded_single_aggregates': 1}})
        self.assertGreater(filled[GAP.isoformat()]['quote_changes'], 3)
        rows = read(profile, 'agg_trade_fill').to_pylist()
        self.assertEqual([row['trade_id'] for row in rows], [t + 5, t + 7, t + 8, t + 9, t + 10])
        self.assertEqual(rows[0], {'symbol': 'BTCUSDT', 'transact_time': day_ms(GAP) + 12, 'trade_id': t + 5,
                                   'price': 9999000000, 'quantity': 100000, 'is_buyer_maker': True})
        self.assertEqual(len(read(profile, 'agg_trade')), 31 * 4 + 3)  # agg_trade holds the archive as it is

    def test_a_month_without_a_break_empties_a_fill_file_an_earlier_crash_left(self):
        month_cache(self.cache, gap=False)
        profile = bars_market(self.addCleanup)
        orphan = forged(profile, 'agg_trade_fill', JAN, 'BTCUSDT', {
            'symbol': ['BTCUSDT'], 'transact_time': [START], 'trade_id': [5], 'price': [1], 'quantity': [1],
            'is_buyer_maker': [True]})
        found = tradeimport.import_month(profile, JAN, self.cache, ['BTCUSDT'], log=quiet)
        self.assertNotIn('filled', found['per_symbol']['BTCUSDT'])
        self.assertTrue(orphan.is_file())
        self.assertEqual(len(read(profile, 'agg_trade_fill')), 0)

    def refusal(self, raw_change) -> Refusal:
        month_cache(self.cache, raw_change)
        profile = bars_market(self.addCleanup)
        caught = refused(tradeimport.import_month, profile, JAN, self.cache, ['BTCUSDT'], log=quiet, error=Refusal)
        self.assertEqual(list(Path(profile['root']).glob('agg_trade*/*/*')), [])
        return caught

    def test_a_fill_lacking_more_consecutive_ids_than_the_day_lacks_elsewhere_refuses(self):
        caught = self.refusal(lambda raw, a, t: [row for row in raw if row[0] not in (t + 8, t + 9)])
        self.assertEqual(caught.code, 'SEQUENCE_GAP')
        self.assertIn('coverage check: the raw archive lacks 2 consecutive trade ids inside the fill, at most 1',
                      caught.message)

    def test_a_raw_archive_whose_quotes_differ_refuses(self):
        caught = self.refusal(lambda raw, a, t: [(row[0], '100.00', *row[2:]) if row[0] == t + 13 else row
                                                 for row in raw])
        self.assertEqual(caught.code, 'SEQUENCE_GAP')
        self.assertIn('quote identity check: quote change', caught.message)

    def test_a_raw_archive_with_a_value_that_is_none_refuses(self):
        for column, text in ((0, 'x'), (1, '0'), (2, '1E-9'), (3, '1.7E12')):
            with self.subTest(column=column):
                caught = self.refusal(lambda raw, a, t, column=column, text=text: [
                    (*row[:column], text, *row[column + 1:]) if row[0] == t + 13 else row for row in raw])
                self.assertEqual(caught.code, 'SEQUENCE_GAP')
                self.assertIn('its raw trades archive does not parse', caught.message)

    def test_a_raw_archive_without_the_trades_inside_refuses_before_reading_quotes(self):
        caught = self.refusal(lambda raw, a, t: [row for row in raw if not t + 7 <= row[0] <= t + 10])
        self.assertEqual(caught.code, 'SEQUENCE_GAP')
        self.assertIn('no raw trade lies between agg_trade_id', caught.message)

    def test_a_raw_archive_not_published_or_failing_its_checksum_refuses(self):
        month_cache(self.cache)
        key = sources.trades_key('BTCUSDT', GAP.isoformat())
        path = self.cache / key
        path.unlink()
        profile = bars_market(self.addCleanup)
        with patch.object(sources, '_get', side_effect=sources._NotPublished(key)):
            caught = refused(tradeimport.import_month, profile, JAN, self.cache, ['BTCUSDT'], log=quiet, error=Refusal)
        self.assertEqual(caught.code, 'SEQUENCE_GAP')
        self.assertIn('its raw trades archive is not published', caught.message)

        def answer(url, target=None, **_):
            if url.endswith('.CHECKSUM'):
                return b'0' * 64 + b'  archive.zip\n'
            target.write_bytes(b'not the archive')
            return b''

        with patch.object(sources, '_get', side_effect=answer):
            caught = refused(tradeimport.import_month, profile, JAN, self.cache, ['BTCUSDT'], log=quiet, error=Refusal)
        self.assertEqual(caught.code, 'CHECKSUM_MISMATCH')
        self.assertEqual(list(Path(profile['root']).glob('agg_trade*/*/*')), [])

    def test_a_trade_omitted_without_a_break_is_filled_on_a_day_with_one(self):
        # BTCUSDT 2021-02-24 omits three trades between aggregates of contiguous ids (#5434)
        day, at = GAP.isoformat(), day_ms(GAP)
        aggs, raw, a, t = gap_day(at, 1, 1)
        aggs += [(a, '100.02', '0.001', t, t, at + 19, False), (a + 1, '100.00', '0.001', t + 2, t + 2, at + 21, True)]
        raw += [(t, '100.02', '0.001', at + 19, False), (t + 1, '99.50', '0.001', at + 20, True),
                (t + 2, '100.00', '0.001', at + 21, True)]
        archive(self.cache, day, aggs)
        raw_archive(self.cache, day, raw)
        found = gapfill.day_fill(self.cache, 'BTCUSDT', day)
        self.assertEqual(found.rows['trade_id'].tolist(), [6, 8, 9, 10, 11, t + 1])
        self.assertEqual((found.readings['fill_rows'], found.readings['omitted_rows']), (6, 1))
        self.assertEqual(found.breaks, {(4, 7)})

    def test_a_trade_an_earlier_aggregate_covers_is_not_omitted(self):
        # 10 covers 18-27; the ids after it step back inside it, chained (12, 13) or not (11, 12)
        rows = [(10, 1, 18, 27, 0, False), (11, 1, 20, 21, 1, False), (12, 1, 23, 23, 2, False),
                (13, 1, 24, 24, 3, False), (14, 1, 28, 28, 4, False), (15, 1, 30, 30, 5, False)]
        for size in (1, 2, len(rows)):
            scan = gapfill._Scan('BTCUSDT 2025-01-15')
            for at in range(0, len(rows), size):
                scan.add(batch(rows[at:at + size]))
            self.assertEqual((scan.finish(), scan.omitted), ([], [(28, 30)]), size)

    def test_a_break_at_the_days_start_or_reaching_its_last_aggregate_is_not_filled(self):
        day = '2025-01-02'
        at = day_ms(date(2025, 1, 2))
        aggs, raw, _, _ = plain_day(at, 10, 20)
        archive(self.cache, day, aggs)
        raw_archive(self.cache, day, raw)
        caught = refused(gapfill.day_fill, self.cache, 'BTCUSDT', day, error=Refusal)
        self.assertEqual(caught.code, 'SEQUENCE_GAP')
        self.assertIn('one at its start, against the day before, is not filled', caught.message)
        archive(self.cache, day, aggs[:3] + [(20, *aggs[3][1:3], 30, 31, *aggs[3][5:])])
        caught = refused(gapfill.day_fill, self.cache, 'BTCUSDT', day, error=Refusal)
        self.assertIn("reach the day's last aggregate", caught.message)


def batch(rows) -> pa.RecordBatch:
    """agg_trade rows (agg_trade_id, price, first, last, time, maker) as quotes.TRADE_COLUMNS."""
    ids, prices, firsts, lasts, times, makers = zip(*rows, strict=True)
    return pa.RecordBatch.from_arrays([pa.array(times, schema.INT), pa.array(ids, schema.INT), pa.array(prices, schema.INT),
                                       pa.array(firsts, schema.INT), pa.array(lasts, schema.INT), pa.array(makers)],
                                      names=quotes.TRADE_COLUMNS)


def fill_of(rows) -> dict:
    """Fill rows (trade_id, price, time, maker) as quotes.FILL_COLUMNS arrays."""
    ids, prices, times, makers = zip(*rows, strict=True) if rows else ((), (), (), ())
    return {'trade_id': np.array(ids, np.int64), 'price': np.array(prices, np.int64),
            'quantity': np.ones(len(ids), np.int64), 'transact_time': np.array(times, np.int64),
            'is_buyer_maker': np.array(makers, bool)}


class GapFillReadTests(unittest.TestCase):
    """quotes.merged and quotes.derive over a day with fill rows."""

    DAY = [(1, 100, 1, 2, 10, True), (2, 101, 3, 3, 11, False), (5, 101, 8, 9, 14, False), (6, 100, 10, 10, 15, True)]

    def quotes_of(self, batches, fill=None) -> list[tuple]:
        day = batches if fill is None else quotes.merged(batches, fill, 't')
        return [tuple(row.values()) for found in quotes.derive(day, Decimal('0.00000001'), quotes.State(), 't')
                for row in found.to_pylist()]

    def test_fill_rows_take_their_trade_id_place_and_their_break_is_accepted(self):
        fill = fill_of([(4, 99, 12, True), (6, 102, 13, False)])
        merged = [row for found in quotes.merged([batch(self.DAY[:3]), batch(self.DAY[3:])], fill, 't')
                  for row in found.to_pylist()]
        self.assertEqual([(row['agg_trade_id'], row['fill']) for row in merged],
                         [(1, False), (2, False), (-4, True), (-6, True), (5, False), (6, False)])
        self.assertEqual(self.quotes_of([batch(self.DAY)], fill),
                         [(2, 11, 100, 101), (-4, 12, 99, 101), (-6, 13, 99, 102), (5, 14, 99, 101),
                          (6, 15, 100, 101)])
        self.assertEqual(refused(self.quotes_of, [batch(self.DAY)], error=Refusal).code, 'SEQUENCE_GAP')

    def test_a_day_without_fill_rows_reads_as_it_did(self):
        draw = np.random.default_rng(20261215)
        count = 3_000
        makers = draw.random(count) < 0.5
        prices = 1_000 + np.cumsum(draw.integers(-1, 2, count)) + np.where(makers, 0, 1)
        ids = np.arange(1, count + 1)
        rows = list(zip(ids.tolist(), prices.tolist(), ids.tolist(), ids.tolist(), (ids * 3).tolist(),
                        makers.tolist(), strict=True))
        day = pa.Table.from_batches([batch(rows)])
        plain = self.quotes_of(day.to_batches(250))
        self.assertEqual(self.quotes_of(day.to_batches(250), fill_of([])), plain)

    def test_a_break_without_fill_rows_between_or_a_misplaced_fill_row_refuses(self):
        two = [*self.DAY, (9, 100, 14, 14, 17, True)]  # a second break, 6 -> 9
        caught = refused(self.quotes_of, [batch(two)], fill_of([(4, 99, 12, True)]), error=Refusal)
        self.assertEqual(caught.code, 'SEQUENCE_GAP')
        self.assertIn('after agg_trade_id 6 comes 9) and no fill row lies between', caught.message)
        for fill, code, why in [
                ([(4, 99, 12, True), (9, 99, 14, True)], 'CHECK_FAILED', 'inside an aggregate'),
                ([(4, 99, 12, True), (12, 99, 16, True)], 'CHECK_FAILED', "after the day's last aggregate"),
                ([(0, 99, 9, True), (4, 99, 12, True)], 'CHECK_FAILED', "before the day's first aggregate"),
                ([(6, 99, 13, True), (4, 99, 12, True)], 'CHECK_FAILED', 'not in trade-id order')]:
            with self.subTest(fill=fill):
                caught = refused(self.quotes_of, [batch(self.DAY)], fill_of(fill), error=Refusal)
                self.assertEqual(caught.code, code)
                self.assertIn(why, caught.message)
        # A fill row on a day whose aggregate ids never break.
        day = [(1, 100, 1, 2, 10, True), (2, 101, 4, 4, 11, False), (3, 101, 5, 5, 12, False)]
        caught = refused(self.quotes_of, [batch(day)], fill_of([(3, 99, 10, True)]), error=Refusal)
        self.assertEqual((caught.code, 'lies on a day without a break' in caught.message), ('CHECK_FAILED', True))


class GapFillUseTests(unittest.TestCase):
    """The quote states and trade ticks an export reads across a filled break."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='gapfill-use-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.cache = Path(cls.temp.name) / 'cache'
        with patch.object(sources, '_get', side_effect=AssertionError('network access in a cached test')):
            cls.first = month_cache(cls.cache)
        cls.aggs, cls.raw, _, _ = gap_day(day_ms(GAP), *cls.first)

    def imported(self) -> dict:
        profile = bars_market(self.addCleanup, '0.001')
        tradeimport.import_month(profile, JAN, self.cache, ['BTCUSDT'], log=quiet)
        return profile

    def merged_rows(self) -> list[tuple]:
        """GAP's rows in trade-id order, as (time, id, price, maker): its aggregates (agg ids) and its fill rows (trade
        ids negated)."""
        a, t = self.first
        fill = {t + 5, t + 7, t + 8, t + 9, t + 10}
        rows = [(first, (moment, identity, aggtrades.scaled(price, 'p'), maker))
                for identity, price, _, first, _, moment, maker in self.aggs]
        rows += [(identity, (moment, -identity, aggtrades.scaled(price, 'p'), maker))
                 for identity, price, _, moment, maker in self.raw if identity in fill]
        return [row for _, row in sorted(rows)]

    def test_quotes_derive_across_the_gap_from_the_fill_rows_in_place(self):
        profile = self.imported()
        market = files.open_market(profile, 'reader')
        low = day_ms(GAP)
        found = np.concatenate(list(quotes.states(market, files.latest_market_day(market), 'BTCUSDT',
                                                  Decimal('0.01'), low, low + sources.DAY)))
        expected = []
        bid = ask = None
        for moment, _, price, maker in self.merged_rows():
            bid, ask = (price, ask) if maker else (bid, price)
            if bid is not None and ask is not None and bid >= ask:
                bid, ask = (bid, bid + 1_000_000) if maker else (ask - 1_000_000, ask)
            if bid is not None and ask is not None and (not expected or expected[-1][1:] != (bid, ask)):
                expected.append((moment, bid, ask))
        self.assertEqual([tuple(row) for row in found.tolist()], expected)  # the day before ended at these quotes
        self.assertIn(low + 14, found[:, 0].tolist())  # a state from the fill rows

    def test_trade_ticks_cross_the_gap_with_the_fill_rows_raw_trade_ids(self):
        from nautilus_trader.persistence import ParquetDataCatalog
        profile = self.imported()
        low = day_ms(GAP) * 10**6
        done = export.export_catalogs(profile, None, ['BTCUSDT'], low, low + sources.DAY * 10**6, fresh=True,
                                      root=Path(self.temp.name), workers=1, include_trades=True, include_quotes=False)
        ticks = ParquetDataCatalog(str(Path(done['root']) / 'BTCUSDT')).query_trade_ticks()
        expected = [(moment * 10**6, str(identity) if identity > 0 else f't{-identity}')
                    for moment, identity, _, _ in self.merged_rows()]
        self.assertEqual([(tick.ts_init, tick.trade_id.value) for tick in ticks], expected)
        self.assertEqual(done['receipts']['BTCUSDT']['pieces'][0]['counts']['trade'], len(expected))


if __name__ == '__main__':
    unittest.main()
