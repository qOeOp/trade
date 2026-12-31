"""Market directories for the import tests: a throwaway one per test, `seed` writing files the way the bar import
does for tests that need a market without stitching sources, and files written by hand, as another hand changing a
market outside the imports would."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import json
import shutil
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from market import files, schema, series, store
from shared import clock


def directory(cleanup) -> dict:
    """The profile of a new empty market directory, removed by `cleanup` (a test's addCleanup)."""
    root = tempfile.mkdtemp(prefix="market-")
    cleanup(shutil.rmtree, root, True)
    return {"root": root}


def _months(batch: pa.RecordBatch, table: str):
    """The batch split by the month of its time column, in month order."""
    days = [clock.ms_day(at) for at in batch.column(schema.TABLES[table].time).to_pylist()]
    for month in sorted({day.replace(day=1) for day in days}):
        low, high = clock.day_ms(month), clock.day_ms(clock.next_month(month))
        yield month, batch.filter(pa.array([low <= clock.day_ms(day) < high for day in days]))


def merged(market: files.Market, table: str, month: date | None, symbol: str | None, batch: pa.RecordBatch) -> files.Written:
    """The file of `month` written with `batch` added to what it holds, in key order."""
    definition = schema.TABLES[table]
    low, high = (clock.day_ms(month), clock.day_ms(clock.next_month(month))) if month else (None, None)
    stored = list(files.scan(market, None, table, [symbol] if symbol else None, low, high))
    rows = pa.Table.from_batches([*stored, batch], definition.schema)
    order = [(name, "ascending") for name in definition.key]
    return files.write_file(market, table, month, symbol, rows.sort_by(order).combine_chunks().to_batches())


def seed(profile: dict, *, month: str, through: str, terms: list[tuple[str, dict]], bars: dict,
         funding: dict | None = None, members: list[tuple] = (), observed_at: int = 1) -> str:
    """One bar import's files: terms [(symbol, {increments})], bars {(symbol, price_type): integer columns}, funding
    {symbol: [(time, Decimal rate)]}, universe members [(month date, symbol)]. The market day of the day before `through`."""
    classification = {"contract_type": "PERPETUAL", "quote_asset": "USDT", "underlying_type": "COIN",
                      "underlying_sub_types": []}
    market = files.open_market(profile, "import")
    with files.lock(market):
        written = []
        if terms:
            written.append(merged(market, "instrument", None, None, store.instrument_batch(
                [(symbol, observed_at, {"terms_source": "exchange_info", **item, "min_quantity": "0.001",
                                        "max_quantity": "1000", "max_market_quantity": None, "min_notional": "5",
                                        "min_price": "0.01", "max_price": "1000000", "classification": classification})
                 for symbol, item in sorted(terms)])))
        settlements = sorted((symbol, at, rate) for symbol, rows in (funding or {}).items() for at, rate in rows)
        if settlements:
            batch = store.funding_batch(settlements)
            written += [merged(market, "funding", at, None, part) for at, part in _months(batch, "funding")]
        for at in sorted({at for at, _ in members}):
            written.append(store._members_file(market, at, sorted(symbol for day, symbol in members if day == at)))
        if bars:
            batches = [pa.RecordBatch.from_pydict(
                {"symbol": [symbol] * len(columns["ts_open"]), "price_type": [kind] * len(columns["ts_open"]),
                 **{name: columns[name] for name in series.COLUMNS}}, schema=schema.BAR.schema)
                for (symbol, kind), columns in sorted(bars.items())]
            batch = pa.Table.from_batches(batches, schema.BAR.schema).combine_chunks().to_batches()[0]
            written += [merged(market, "bar", at, None, part) for at, part in _months(batch, "bar")]
        files.place(market, written)
    return (date.fromordinal(date.fromisoformat(through).toordinal() - 1)).isoformat()


def seed_klines(profile: dict, symbol: str, days: list[date], volume: int = 1) -> None:
    """The contract's daily klines of `days`, each of `volume`, added to what its files hold."""
    market, price = files.open_market(profile, "import"), [100 * 10**8] * len(days)
    batch = pa.RecordBatch.from_pydict(
        {"symbol": [symbol] * len(days), "interval": ["1d"] * len(days), "ts_open": [clock.day_ms(day) for day in days],
         **dict.fromkeys(("open", "high", "low", "close"), price), "volume": [volume] * len(days)}, schema=schema.KLINE.schema)
    with files.lock(market):
        files.place(market, [merged(market, "kline", month, symbol, part) for month, part in _months(batch, "kline")])


def forged(profile: dict, table: str, month: date | None = None, symbol: str | None = None,
           rows: dict | None = None) -> Path:
    """A file of `rows` (columns by name) in `table`, in place of the one there (of a pool table, of `symbol`'s part of it),
    that no import wrote and no check read."""
    path = Path(profile["root"]) / files.relative_path(table, month, symbol)
    path.parent.mkdir(parents=True, exist_ok=True)
    definition, new = schema.TABLES[table], pa.table(rows or {}, schema=schema.TABLES[table].schema)
    if definition.layout != "pool":
        pq.write_table(new, path)
        return path
    held = pq.ParquetFile(path) if path.is_file() else None
    parts = {own: None if group is None else held.read_row_group(group) for own, (group, _) in files._contracts(held, definition).items()} if held else {}
    parts[symbol] = new if new.num_rows else None
    with pq.ParquetWriter(path.with_suffix(".new"), definition.schema) as writer:
        for _, part in sorted(parts.items()):
            if part is not None:
                writer.write_table(part)
        writer.add_key_value_metadata({files.NONE: json.dumps(sorted(own for own, part in parts.items() if part is None))})
    path.with_suffix(".new").rename(path)
    return path


def dropped(profile: dict, table: str, month: date, symbol: str) -> None:
    """The month's file of a pool table without `symbol`: as if its month had never been imported."""
    market = files.open_market(profile, "import")
    others = {str(entry.symbol) for entry in files.entries(market, table, None, clock.day_ms(month), clock.day_ms(clock.next_month(month)))}
    with files.lock(market):
        files.place(market, [files.write_contracts(market, table, month, {}, only=others - {symbol})])


def read(profile: dict, table: str, symbols: list[str] | None = None, start_ms: int | None = None,
         end_ms: int | None = None, market_day: str | None = None) -> pa.Table:
    """The table's rows at `market_day` (every row by default) in key order."""
    market = files.open_market(profile, "reader")
    definition = schema.TABLES[table]
    return pa.Table.from_batches(list(files.read_table(market, market_day, table, symbols, start_ms, end_ms)),
                                 definition.schema)
