"""Complete source aggTrades imported into throwaway market directories, and the exports and coverage that
read them. No active market or real network."""

from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
import hashlib
import http.client
import http.server
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pyarrow.parquet as pq

from cli import main
from market import aggtrades as trades, directory as market_directory, export, files, follow, quotes, sources, tradeimport
from shared.errors import Refusal
from tests.market.directory import directory, read, seed
from tests.market.exchange import aggtrades_csv, day_ms, zipped
from tests.helpers import refused


JAN = date(2025, 1, 1)
START = day_ms(JAN)


def archive(root, day, rows, header=True, symbol='BTCUSDT', text=None):
    text = aggtrades_csv(rows) if text is None else text
    if not header:
        text = text.split('\n', 1)[1]
    key = sources.aggtrades_key(symbol, day)
    target = Path(root) / key
    target.parent.mkdir(parents=True, exist_ok=True)
    body = zipped(Path(key).name.removesuffix('.zip') + '.csv', text)
    target.write_bytes(body)
    target.with_name(target.name + '.CHECKSUM').write_text(hashlib.sha256(body).hexdigest() + '  archive.zip\n')
    return target


BLOCK = 100  # CSV bytes: about two rows a block


def pulled(path, state, day='2025-01-01'):
    """The rows `batches` gives, one list a batch."""
    return [[tuple(row.values()) for row in batch.to_pylist()]
            for batch in trades.batches(path, 'BTCUSDT', day, state, BLOCK)]


def source_rows(at, identity):
    return [(identity, '100.00000001', '0.12345678', identity * 2, identity * 2 + 1, at + 10, True),
            (identity + 1, '100.01000000', '0.10000001', identity * 2 + 2, identity * 2 + 2, at + 10, False)]


class CodecTests(unittest.TestCase):
    def test_exact_scale_is_independent_of_decimal_context_and_covers_int64_boundary(self):
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(trades.scaled('92233720368.54775807', 'price'), (1 << 63) - 1)
            self.assertEqual(trades.scaled('0.0000000100000000', 'quantity'), 1)
            self.assertEqual(trades.scaled('12345.12345678', 'price'), 1234512345678)
        for text in ('0.000000001', '92233720368.54775808', '100000000000000000000000000000.00000001',
                     '1E+1000000000', '1E-1000000000'):
            with self.subTest(text=text):
                caught = refused(trades.scaled, text, 'price')
            self.assertEqual(caught.code, 'SCALE_LOSS')
        for text in ('NaN', 'Infinity', '-1', '0', 'oops'):
            with self.subTest(text=text):
                caught = refused(trades.scaled, text, 'quantity')
            self.assertEqual(caught.code, 'SOURCE_SHAPE')

    def test_stream_retains_every_field_equal_timestamps_headers_and_no_header(self):
        with tempfile.TemporaryDirectory() as temp:
            for header in (True, False):
                path = archive(temp, '2025-01-01', source_rows(START, 7) + source_rows(START + 20, 9), header)
                state = trades.State()
                chunks = pulled(path, state)
                self.assertGreater(len(chunks), 1)
                self.assertEqual(sum(chunks, []), [('BTCUSDT', START + 10, 7, 10000000001, 12345678, 14, 15, True),
                                                   ('BTCUSDT', START + 10, 8, 10001000000, 10000001, 16, 16, False),
                                                   ('BTCUSDT', START + 30, 9, 10000000001, 12345678, 18, 19, True),
                                                   ('BTCUSDT', START + 30, 10, 10001000000, 10000001, 20, 20, False)])
                self.assertEqual((state.last_id, state.last_time, state.last_trade), (10, START + 30, 20))

    def test_any_other_spelling_of_a_value_reads_the_same_values(self):
        plain = source_rows(START, 7) + source_rows(START + 20, 9)
        expected = [('BTCUSDT', START + 10, 7, 10000000001, 12345678, 14, 15, True),
                    ('BTCUSDT', START + 10, 8, 10001000000, 10000001, 16, 16, False),
                    ('BTCUSDT', START + 30, 9, 10000000001, 12345678, 18, 19, True),
                    ('BTCUSDT', START + 30, 10, 1000000000000, 10000001, 20, 20, False)]
        head, *lines = aggtrades_csv(plain).splitlines(keepends=True)
        last = lines[3].split(',')
        spellings = {'exponent': '1.0E+4', 'finer zeros': '10000.000000000', 'leading zeros': '00000010000',
                     'quoted': '"10000"', 'spaced': ' 10000'}
        with tempfile.TemporaryDirectory() as temp:
            for name, price in spellings.items():
                text = head + ''.join(lines[:3]) + ','.join([last[0], price, *last[2:]])
                with self.subTest(spelling=name):
                    self.assertEqual(sum(pulled(archive(temp, '2025-01-01', [], text=text), trades.State()), []),
                                     expected)
            for price, code in (('1.0000000000001E+4', 'SCALE_LOSS'), ('1.0E+4.0', 'SOURCE_SHAPE')):
                text = head + ''.join(lines[:3]) + ','.join([last[0], price, *last[2:]])
                caught = refused(pulled, archive(temp, '2025-01-01', [], text=text), trades.State())
                self.assertEqual(caught.code, code, price)
                self.assertIn(price, caught.message)
            text = aggtrades_csv(plain).replace('true', 'True')
            self.assertEqual(sum(pulled(archive(temp, '2025-01-01', [], text=text), trades.State()), []),
                             [*expected[:3], (*expected[3][:3], 10001000000, *expected[3][4:])])
            # A byte order mark, an empty line, and an ID that is not plain digits.
            for text in ('\ufeff' + aggtrades_csv(plain), '\ufeff' + ''.join(lines), aggtrades_csv(plain) + '\n',
                         *(head + spelled + lines[0][1:] for spelled in (' 7', '+7', '0_7', '7.0', '7' * 19, ''))):
                caught = refused(pulled, archive(temp, '2025-01-01', [], text=text), trades.State())
                self.assertEqual(caught.code, 'SOURCE_SHAPE')

    def test_gap_duplicate_time_reversal_wrong_day_and_no_trades_refuse(self):
        with tempfile.TemporaryDirectory() as temp:
            for identities, times, code in [((1, 2, 4), (10, 11, 12), 'SEQUENCE_GAP'),
                                            ((1, 2, 2), (10, 11, 12), 'SEQUENCE_GAP'),
                                            ((1, 2, 3), (11, 12, 10), 'SOURCE_SHAPE'),
                                            ((1, 2, 3), (10, 11, -1), 'SOURCE_SHAPE')]:
                rows = [(i, '100', '0.1', i, i, START + t, True) for i, t in zip(identities, times, strict=True)]
                path = archive(temp, '2025-01-01', rows)
                with self.subTest(identities=identities, times=times):
                    caught = refused(pulled, path, trades.State())
                self.assertEqual(caught.code, code)
            path = archive(temp, '2025-01-01', source_rows(START, 7))
            caught = refused(pulled, path, trades.State(5, START - 1))
            self.assertEqual(caught.code, 'SEQUENCE_GAP')
            self.assertIn('after agg_trade_id 5 comes 7', caught.message)
            caught = refused(pulled, archive(temp, '2025-01-01', []), trades.State())
            self.assertEqual((caught.code, caught.message), ('SOURCE_SHAPE', 'BTCUSDT 2025-01-01: the archive holds no trades'))
            only = '7,100.5,0.1,7,7,' + str(START) + ',true'
            for text in (only, only + '\n'):  # a day's one trade without a header, its line ended or not
                self.assertEqual(sum(pulled(archive(temp, '2025-01-01', [], text=text), trades.State()), []),
                                 [('BTCUSDT', START, 7, 10050000000, 10000000, 7, 7, True)])

    def test_the_first_faulty_row_of_a_day_is_the_one_refused(self):
        def row(at, **changed) -> list:
            fields = dict(zip(trades.COLUMNS, (at, '100', '0.1', at, at, START + at, 'true'), strict=True))
            return [str(value) for value in {**fields, **changed}.values()]

        faults = {'gap': (lambda at: row(at, agg_trade_id=at + 10), 'SEQUENCE_GAP', 'after agg_trade_id {} comes {})'),
                  'torn': (lambda at: row(at)[:3], 'SOURCE_SHAPE', 'expected seven columns, found 3'),
                  'long': (lambda at: [*row(at), '1'], 'SOURCE_SHAPE', 'expected seven columns, found 8'),
                  'id': (lambda at: row(at, last_trade_id='x'), 'SOURCE_SHAPE', 'no integer'),
                  'ends': (lambda at: row(at, last_trade_id=at - 1), 'SOURCE_SHAPE', 'first/last trade ID'),
                  'maker': (lambda at: row(at, is_buyer_maker='yes'), 'SOURCE_SHAPE', 'maker flag'),
                  'late': (lambda at: row(at, transact_time=START), 'SOURCE_SHAPE', 'goes backwards'),
                  'day': (lambda at: row(at, transact_time=START + sources.DAY), 'SOURCE_SHAPE', 'outside its UTC'),
                  'price': (lambda at: row(at, price='1E-9'), 'SCALE_LOSS', "price: '1E-9'"),
                  'quantity': (lambda at: row(at, quantity='0.0'), 'SOURCE_SHAPE', "quantity: invalid decimal '0.0'")}
        with tempfile.TemporaryDirectory() as temp:
            for first, (fault, code, why) in faults.items():
                for (second, (other, _, _)), (at, later) in itertools.product(faults.items(), ((6, 9), (7, 8))):
                    lines = [row(at) for at in range(1, 13)]
                    lines[at - 1], lines[later - 1] = fault(at), other(later)
                    text = '\n'.join(','.join(line) for line in lines) + '\n'
                    path = archive(temp, '2025-01-01', [], text=text)
                    for block in (BLOCK, trades.BLOCK_BYTES):  # the faults in two blocks and in one
                        with self.subTest(first=first, second=second, at=at, block=block):
                            caught = refused(list, trades.batches(path, 'BTCUSDT', '2025-01-01', trades.State(), block))
                            self.assertEqual(caught.code, code)
                            self.assertIn(why.format(at - 1, at + 10), caught.message)

    def test_repeated_id_imports_a_later_distinct_trade_and_refuses_any_other_repeat(self):
        with tempfile.TemporaryDirectory() as temp:
            rows = [(1, '100', '0.1', 1, 1, START + 10, True), (1, '101', '0.2', 3, 3, START + 11, False),
                    (2, '102', '0.3', 4, 4, START + 12, True)]
            path = archive(temp, '2025-01-01', rows)
            state = trades.State()
            found = sum(pulled(path, state), [])
            self.assertEqual([row[1:3] for row in found], [(START + 10, 1), (START + 11, 1), (START + 12, 2)])
            self.assertEqual((state.last_id, state.last_trade), (2, 4))
            for second in [(1, '100', '0.2', 1, 1, START + 10, True), (1, '101', '0.2', 3, 3, START + 10, False),
                           (1, '101', '0.2', 1, 1, START + 11, False)]:
                path = archive(temp, '2025-01-01', [rows[0], second])
                with self.subTest(second=second):
                    caught = refused(pulled, path, trades.State())
                self.assertEqual(caught.code, 'SEQUENCE_GAP')

    def test_a_row_spelled_as_the_row_before_it_is_dropped_and_the_day_reads_as_without_it(self):
        # ETHUSDT and SOLUSDT 2022-09-11 are published with every row twice (#5434)
        rows = [(i, f'{i % 3}.00000001', '0.00000001', i, i, START + 10 * i, i % 2 == 0) for i in range(200)]
        twice = [row for row in rows for _ in range(2)]
        exponent = [(*row[:2], '1E+7', *row[3:]) if row[0] == 150 else row for row in rows]
        with tempfile.TemporaryDirectory() as temp:
            for name, plain, repeated in [('twice', rows, twice), ('thrice', rows, [*twice[:2], twice[0], *twice[2:]]),
                                          ('exponent', exponent, [row for row in exponent for _ in range(2)])]:
                expected = sum(pulled(archive(temp, '2025-01-01', plain), trades.State()), [])
                path = archive(temp, '2025-01-01', repeated)
                for block in (256, trades.BLOCK_BYTES):  # a repeat within a block and across two
                    with self.subTest(name=name, block=block):
                        state = trades.State()
                        found = [row for item in trades.batches(path, 'BTCUSDT', '2025-01-01', state, block)
                                 for row in zip(*(column.to_pylist() for column in item.columns), strict=True)]
                        self.assertEqual(found, [tuple(row) for row in expected])
                        self.assertEqual((state.last_id, state.last_trade), (199, 199))

    def test_bounded_download_verifies_checksum_before_promoting_cache(self):
        body = b'x' * (sources.DOWNLOAD_BYTES * 2 + 7)
        checksum = hashlib.sha256(body).hexdigest().encode() + b'  archive.zip\n'

        def reply(data, left=0):
            stream = io.BytesIO(data)
            return Mock(status=200, headers={}, will_close=False, length=left, read=Mock(side_effect=stream.read))

        replies = reply(checksum), reply(body)
        connection = Mock()
        connection.getresponse.side_effect = replies
        with tempfile.TemporaryDirectory() as temp, patch.object(sources, '_connection', return_value=connection):
            path = sources.fetch_archive(Path(temp), 'test.zip')
            self.assertEqual(path.read_bytes(), body)
            self.assertTrue(all(call.args == (sources.DOWNLOAD_BYTES,) for call in replies[1].read.call_args_list))
            self.assertEqual(sources.fetch_archive(Path(temp), 'test.zip'), path)
            self.assertEqual(connection.request.call_count, 2)

    def test_a_download_cut_short_is_asked_again_with_backoff(self):
        body, asked = b'x' * 5000, []
        checksum = hashlib.sha256(body).hexdigest().encode()

        class Cut(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                data = checksum if self.path.endswith('.CHECKSUM') else body
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data[:len(data) // 2] if asked.count(self.path) == 1 and data is body else data)

            def log_message(self, *_):
                pass

        server = http.server.HTTPServer(('127.0.0.1', 0), Cut)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as temp, patch.object(sources.time, 'sleep') as slept, patch.object(
                sources, '_connection', lambda host: http.client.HTTPConnection('127.0.0.1', server.server_port)):
            self.assertEqual(sources.fetch_archive(Path(temp), 'test.zip').read_bytes(), body)
        self.assertEqual((len(asked), slept.call_count), (3, 1))


def fixture_archives(cache: Path) -> list[tuple]:
    """Two trades a day of BTCUSDT from the eve through January, in `cache`; January's stored rows."""
    expected = []
    for index, at in enumerate(range(START - sources.DAY, day_ms(date(2025, 2, 1)), sources.DAY)):
        day = datetime.fromtimestamp(at / 1000, UTC).date().isoformat()
        rows = source_rows(at, 1 + index * 2)
        rows = [(r[0], f'{100 + index}.{offset:02d}', *r[2:]) for offset, r in enumerate(rows)]
        archive(cache, day, rows, header=index % 2 == 0)
        if at >= START:
            for identity, price, quantity, first, last, moment, maker in rows:
                expected.append(('BTCUSDT', moment, identity, trades.scaled(price, 'price'),
                                 trades.scaled(quantity, 'quantity'), first, last, maker))
    return expected


def bars_market(cleanup, size='0.001') -> dict:
    """A market directory holding BTCUSDT's January bars."""
    profile = directory(cleanup)
    count = 31 * 1440
    times = START + np.arange(count, dtype=np.int64) * 60_000
    price = np.full(count, 100 * 10**8, dtype=np.int64)
    columns = {'ts_open': times, **{name: price for name in ('open', 'high', 'low', 'close')},
               'volume': np.full(count, 10000, dtype=np.int64)}
    seed(profile, month='2025-01', through='2025-02-01',
         terms=[('BTCUSDT', {'price_increment': '0.01', 'size_increment': size})],
         bars={('BTCUSDT', 'LAST'): columns, ('BTCUSDT', 'MARK'): {**columns, 'volume': np.zeros(count, np.int64)}},
         funding={'BTCUSDT': [(START + 8 * 3_600_000 * i, Decimal('0.0001')) for i in range(31 * 3)]},
         members=[(date(2025, 2, 1), 'BTCUSDT')])  # January's last day waits for them
    return profile


def stored(profile: dict, market_day: str | None = None) -> list[tuple]:
    return [tuple(row.values()) for row in read(profile, 'agg_trade', market_day=market_day).to_pylist()]


def trade_files(profile: dict) -> list[str]:
    """Every file under the table's directory, an abandoned temporary file included."""
    root = Path(profile['root']) / 'agg_trade'
    return sorted(path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_file())


class CompleteImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='aggtrades-test-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.cache = Path(cls.temp.name) / 'cache'
        cls.expected = fixture_archives(cls.cache)

    def market(self, size='0.001'):
        return bars_market(self.addCleanup, size)

    def test_complete_month_exact_fidelity_metadata_and_the_cli(self):
        profile = self.market()
        home = Path(self.temp.name) / ('home-' + self._testMethodName)
        with patch.dict(os.environ, {'TRADE_LEDGER_HOME': str(home)}):
            empty = directory(self.addCleanup)
            made = market_directory.init_market('agg', Path(empty['root']), 'isolated')
            self.assertEqual(json.loads(Path(made['profile']).read_text()),
                             {'name': 'agg', 'holds': 'market', 'kind': 'isolated', 'root': empty['root']})
            shutil.copytree(profile['root'], empty['root'], dirs_exist_ok=True)
            with patch('sys.stdout', new_callable=io.StringIO) as out, patch('sys.stderr', new_callable=io.StringIO):
                rc = main.main(['market', 'import-trades', '--market', made['profile'], '--month', '2025-01',
                                '--symbols', 'BTCUSDT', '--cache-root', str(self.cache)])
        result = json.loads(out.getvalue())
        self.assertEqual(rc, 0)
        self.assertEqual((result['rows'], list(result['per_symbol']), result['codec']), (62, ['BTCUSDT'], trades.CODEC))
        profile = empty
        self.assertEqual(stored(profile), self.expected)
        self.assertEqual(stored(profile, JAN.isoformat()), [row for row in self.expected if row[1] < START + sources.DAY])
        self.assertEqual(trade_files(profile), ['2025-01/BTCUSDT.parquet'])
        self.assertEqual(refused(tradeimport.import_month, profile, JAN, self.cache, ['BTCUSDT'], log=lambda _: None,
                                 error=Refusal).code, 'MONTH_EXISTS')

    def test_late_gap_or_precision_failure_writes_nothing_and_the_import_lock_is_shared(self):
        profile = self.market()
        for bad, code in [('gap', 'SEQUENCE_GAP'), ('precision', 'SCALE_LOSS')]:
            with tempfile.TemporaryDirectory() as temp:
                shutil.copytree(self.cache, temp, dirs_exist_ok=True)
                at = START + 30 * sources.DAY
                rows = source_rows(at, 63)
                if bad == 'gap':
                    rows[1] = (99, *rows[1][1:])
                else:
                    rows[1] = (rows[1][0], rows[1][1], '0.000000001', *rows[1][3:])
                archive(temp, '2025-01-31', rows)
                with self.subTest(bad=bad):
                    caught = refused(tradeimport.import_month, profile, JAN, Path(temp), ['BTCUSDT'], log=lambda _: None)
                self.assertEqual(caught.code, code)
            self.assertEqual(trade_files(profile), [])
        with files.lock(files.open_market(profile, 'import')):
            self.assertEqual(refused(tradeimport.import_month, profile, JAN, self.cache, ['BTCUSDT'],
                                     error=Refusal).code, 'CONCURRENT_IMPORT')

    def test_contracts_of_one_month_are_written_at_once_one_file_each_and_a_refusal_keeps_the_others(self):
        days = list(enumerate(range(START - sources.DAY, day_ms(date(2025, 2, 1)), sources.DAY)))
        for bad in (False, True):
            profile = self.market()
            with tempfile.TemporaryDirectory() as temp:
                shutil.copytree(self.cache, temp, dirs_exist_ok=True)
                for index, at in days:
                    rows = source_rows(at, 1 + index * 2)
                    if bad and index == len(days) - 1:
                        rows[1] = (99, *rows[1][1:])
                    archive(temp, datetime.fromtimestamp(at / 1000, UTC).date().isoformat(), rows, symbol='ETHUSDT')
                if bad:
                    caught = refused(tradeimport.import_month, profile, JAN, Path(temp), ['ETHUSDT', 'BTCUSDT'],
                                     log=lambda _: None)
                else:
                    imported = tradeimport.import_month(profile, JAN, Path(temp), ['ETHUSDT', 'BTCUSDT'], log=lambda _: None)
            held = Counter(row[0] for row in stored(profile))
            if bad:
                self.assertEqual(caught.code, 'SEQUENCE_GAP')
                self.assertIn('written meanwhile: BTCUSDT', caught.message)
                self.assertEqual(held, {'BTCUSDT': 62})
                self.assertEqual(trade_files(profile), ['2025-01/BTCUSDT.parquet'])
                continue
            self.assertEqual(held, {'BTCUSDT': 62, 'ETHUSDT': 62})
            self.assertEqual((list(imported['per_symbol']), imported['rows']), (['BTCUSDT', 'ETHUSDT'], 124))
            self.assertEqual(trade_files(profile), ['2025-01/BTCUSDT.parquet', '2025-01/ETHUSDT.parquet'])

    def test_as_many_contracts_are_written_at_once_as_the_cpus_and_the_containers_memory_hold(self):
        profile, given = self.market(), []
        cgroup = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="cgroup-")))
        with patch.object(tradeimport.importers, "contract_files",
                          lambda market, jobs, write, workers, log: given.append(workers) or {}), \
                patch.object(tradeimport.pools, "ROOM", cgroup), patch.dict(os.environ):
            os.environ.pop("TRADE_LOCKS", None)
            for cpus, limit in ((16, None), (1, None), (16, 3 * 2**29), (16, 3 * 2**30)):
                (cgroup / "memory.max").write_text("max\n" if limit is None else f"{limit}\n")
                with patch.object(tradeimport.pools, "CGROUP", cgroup), \
                        patch.object(tradeimport.os, "process_cpu_count", return_value=cpus):
                    tradeimport.import_month(profile, JAN, self.cache, ['ETHUSDT', 'BTCUSDT'], log=lambda _: None)
        self.assertEqual((given, list(cgroup.glob("room-*"))), ([2, 1, 1, 2], []),
                         "no limit; one CPU; 1.5 GiB, of which 1 GiB is the process's own; 3 GiB")

    def test_a_contract_already_holding_the_month_refuses_alone(self):
        profile = self.market()
        tradeimport.import_month(profile, JAN, self.cache, ['BTCUSDT'], log=lambda _: None)
        with tempfile.TemporaryDirectory() as temp:
            shutil.copytree(self.cache, temp, dirs_exist_ok=True)
            for index, at in enumerate(range(START - sources.DAY, day_ms(date(2025, 2, 1)), sources.DAY)):
                archive(temp, datetime.fromtimestamp(at / 1000, UTC).date().isoformat(), source_rows(at, 1 + index * 2),
                        symbol='ETHUSDT')
            caught = refused(tradeimport.import_month, profile, JAN, Path(temp), ['ETHUSDT', 'BTCUSDT'], log=lambda _: None)
        self.assertEqual(caught.code, 'MONTH_EXISTS')
        self.assertIn('written meanwhile: ETHUSDT', caught.message)
        self.assertEqual(Counter(row[0] for row in stored(profile)), {'BTCUSDT': 62, 'ETHUSDT': 62})


class ListingMonthTests(unittest.TestCase):
    """#6605 D4: Binance publishes no aggTrades archive of a day before a contract's listing or after its delisting."""

    def setUp(self):
        self.enterContext(patch.object(sources, '_get', side_effect=lambda url, *_, **__: (_ for _ in ()).throw(sources._NotPublished(url))))
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='aggtrades-listing-')))
        self.lived = [START + n * sources.DAY for n in range(9, 20)]  # ETHUSDT trades from January 10 to 20
        for index, at in enumerate(self.lived):
            archive(self.cache, datetime.fromtimestamp(at / 1000, UTC).date().isoformat(), source_rows(at, 1 + index * 2),
                    symbol='ETHUSDT')

    def market(self, through=31) -> dict:
        """BTCUSDT's bars through day `through`, and ETHUSDT's, which go on without volume once it is delisted."""
        profile = directory(self.addCleanup)
        times = [START + n * sources.DAY + 60_000 for n in range(through)]
        bars = {(symbol, 'LAST'): {'ts_open': times, **{name: [1] * len(times) for name in ('open', 'high', 'low', 'close')},
                                   'volume': [int(symbol == 'BTCUSDT' or at - 60_000 in self.lived) for at in times]}
                for symbol in ('BTCUSDT', 'ETHUSDT')}
        seed(profile, month='2025-01', through=date(2025, 1, 1).replace(day=through).isoformat(), terms=[], bars=bars)
        return profile

    def follow(self, profile) -> tuple[dict, follow.Memory]:
        entries, memory = {'ETHUSDT': {'rows': 0}}, follow.Memory()
        follow._monthly(profile, JAN, ['ETHUSDT'], self.cache, memory, date(2025, 2, 3), lambda _: None, entries)
        return entries['ETHUSDT'], memory

    def test_the_month_is_imported_from_the_listing_through_the_delisting(self):
        profile = self.market()
        entry, memory = self.follow(profile)
        self.assertEqual((entry['rows'], memory.skipped, memory.stopped), (22, {}, {}))
        self.assertEqual(sorted({row[1] // sources.DAY * sources.DAY for row in stored(profile)}), self.lived)
        self.assertTrue(tradeimport.sound(profile, self.cache, 'ETHUSDT', JAN, False))

    def add_bars(self, profile: dict, symbol: str, days: list[int], volume: int = 1) -> None:
        seed(profile, month='2025-01', through='2025-04-01', terms=[], bars={(symbol, 'LAST'): {
            'ts_open': [at + 60_000 for at in days], **{name: [1] * len(days) for name in ('open', 'high', 'low', 'close')},
            'volume': [volume] * len(days)}})

    def january(self, first=0) -> dict:
        """The bars of ETHUSDT's traded days alone, and BTCUSDT's of all of January (`first` 0) or of December too (-31)."""
        profile = directory(self.addCleanup)
        self.add_bars(profile, 'BTCUSDT', [START + n * sources.DAY for n in range(first, 31)])
        self.add_bars(profile, 'ETHUSDT', self.lived)
        return profile

    def imported(self, profile: dict, month=JAN) -> int:
        return tradeimport.import_month(profile, month, self.cache, ['ETHUSDT'], log=lambda _: None)['rows']

    def test_days_without_bars_of_it_are_waited_for_until_the_month_after_shows_it_gone(self):
        february, profile = [START + n * sources.DAY for n in range(31, 59)], self.january()
        self.assertEqual(refused(self.imported, profile).code, 'ARCHIVE_NOT_PUBLISHED')  # February's bars may show it trading
        trading = self.january(-31)
        for symbol in ('BTCUSDT', 'ETHUSDT'):
            self.add_bars(trading, symbol, february)
        self.assertEqual(refused(self.imported, trading).code, 'ARCHIVE_NOT_PUBLISHED')
        for days in (february[:1], february[1:]):
            self.assertEqual(refused(self.imported, profile).code, 'ARCHIVE_NOT_PUBLISHED')
            self.add_bars(profile, 'BTCUSDT', days)
        self.assertEqual(refused(self.imported, profile).code, 'ARCHIVE_NOT_PUBLISHED')  # nor do December's say it was new
        self.add_bars(profile, 'BTCUSDT', [START + n * sources.DAY for n in range(-31, 0)])
        self.assertEqual(self.imported(profile), 22)
        # Listed again on March 10: no archive of the eve of March either, and its trade ids start anew.
        march = [START + n * sources.DAY for n in range(59, 90)]
        self.add_bars(profile, 'BTCUSDT', march)
        self.add_bars(profile, 'ETHUSDT', march[9:])
        for index, at in enumerate(march[9:]):
            archive(self.cache, datetime.fromtimestamp(at / 1000, UTC).date().isoformat(), source_rows(at, 1 + index * 2), symbol='ETHUSDT')
        self.assertEqual(self.imported(profile, date(2025, 3, 1)), 44)

    def test_quotes_are_read_over_the_ends_of_its_trading(self):
        profile = self.market()
        self.imported(profile)
        market = files.open_market(profile, 'reader')

        def inferred(low, high):
            found = list(quotes.states(market, '2025-01-31', 'ETHUSDT', Decimal('0.01'), START + low * sources.DAY, START + high * sources.DAY))
            return [row for part in found for row in part.tolist()]
        whole = inferred(9, 20)
        self.assertTrue(whole)
        self.assertEqual((inferred(0, 31), inferred(0, 5), inferred(25, 31)), (whole, [], []))
        self.assertEqual(inferred(12, 14), [row for row in whole if START + 12 * sources.DAY <= row[0] < START + 14 * sources.DAY])

    def test_a_day_it_traded_on_is_still_waited_for_and_so_is_every_day_the_bars_do_not_yet_say(self):
        partly = self.market(through=25)
        for profile in (partly, self.market()):
            if profile is not partly:
                sources.forget(self.cache, sources.aggtrades_key('ETHUSDT', '2025-01-20'))
            entry, memory = self.follow(profile)
            self.assertEqual((entry['rows'], memory.skipped, trade_files(profile)), (0, {}, []))
            self.assertEqual(refused(tradeimport.import_month, profile, JAN, self.cache, ['ETHUSDT'], log=lambda _: None).code,
                             'ARCHIVE_NOT_PUBLISHED')


class StoredTradeExportTests(unittest.TestCase):
    """Exports and coverage of imported trades."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='aggtrades-test-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.cache = Path(cls.temp.name) / 'cache'
        cls.expected = fixture_archives(cls.cache)

    def imported(self, size: str) -> dict:
        """A market with January's trades."""
        profile = bars_market(self.addCleanup, size)
        tradeimport.import_month(profile, JAN, self.cache, ['BTCUSDT'], log=lambda _: None)
        return profile

    def test_export_gives_each_stored_trade_as_an_exact_trade_tick_only_on_request(self):
        from nautilus_trader.model import AggressorSide
        from nautilus_trader.persistence import ParquetDataCatalog
        low, high = START * 10**6, (START + sources.DAY) * 10**6
        profile = self.imported('0.00000001')
        from market import coverage
        held = coverage.diagnose_coverage(profile, None, ['BTCUSDT'], '2024-12-31T00:00:00Z', '2025-02-02T00:00:00Z',
                                          None)['coverage'][0]['trades']
        self.assertEqual(held, {'months': [{'month': '2025-01', 'rows': 62}],
                                'first_ms': self.expected[0][1], 'last_ms': self.expected[-1][1],
                                'uncovered_intervals_ms': [[START - sources.DAY, START],
                                                           [day_ms(date(2025, 2, 1)), day_ms(date(2025, 2, 2))]]})
        found = export.export_catalogs(profile, None, ['BTCUSDT'], low, high, fresh=True, root=Path(self.temp.name),
                                       workers=1, tracks=("trade",))
        self.assertEqual(found['receipts']['BTCUSDT']['pieces'][0]['counts']['trade'], 2)
        ticks = ParquetDataCatalog(str(Path(found['root']) / 'BTCUSDT')).query_trade_ticks()
        expected = [row for row in self.expected if START <= row[1] < START + sources.DAY]
        self.assertEqual([(t.ts_init, int(t.trade_id.value), str(t.price), str(t.size), t.aggressor_side)
                          for t in ticks],
                         [(moment * 10**6, identity, f'{price / 10**8:.2f}', f'{quantity / 10**8:.8f}',
                           AggressorSide.SELL if maker else AggressorSide.BUY)
                          for _, moment, identity, price, quantity, _, _, maker in expected])
        plain = export.export_catalogs(profile, None, ['BTCUSDT'], low, high, fresh=True, root=Path(self.temp.name),
                                       workers=1)
        self.assertNotIn('trade', plain['receipts']['BTCUSDT']['pieces'][0]['counts'])
        self.assertFalse(list(Path(plain['root']).rglob('trades')))
        coarse = self.imported('0.001')
        self.assertEqual(refused(export.export_catalogs, coarse, None, ['BTCUSDT'], low, high, fresh=True,
                                 root=Path(self.temp.name), workers=1, tracks=("trade",),
                                 error=Refusal).code, 'TRADE_INEXACT')

    def test_coverage_decodes_trades_only_where_the_window_cuts_their_month(self):
        """A month's trades were decoded whole to learn their first and last time, which its footer holds."""
        from market import coverage
        market, read = files.open_market(self.imported('0.001'), 'reader'), files.file_batches
        for low, high, rows in ((START - sources.DAY, day_ms(date(2025, 2, 2)), self.expected),
                                (START + sources.DAY, day_ms(date(2025, 2, 1)), self.expected[2:])):
            with patch.object(files, 'file_batches', side_effect=read) as decoded:
                found = coverage._held(market, '2025-01-31', 'agg_trade', ['BTCUSDT'], low, high)['BTCUSDT']
            self.assertEqual((found['first_ms'], found['last_ms'], bool(decoded.call_count)),
                             (rows[0][1], rows[-1][1], low > START))
        month = Path(market.root) / 'agg_trade/2025-01/BTCUSDT.parquet'
        pq.write_table(pq.read_table(month, partitioning=None).drop_columns(['is_buyer_maker']), month)
        for low in (START, START + sources.DAY):  # its month whole and cut: a damaged file is refused either way
            with self.assertRaises(Refusal) as error:
                coverage._held(market, '2025-01-31', 'agg_trade', ['BTCUSDT'], low, day_ms(date(2025, 2, 1)))
            self.assertEqual(error.exception.code, 'CHECK_FAILED')

if __name__ == '__main__':
    unittest.main()
