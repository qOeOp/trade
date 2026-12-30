"""The market directory (`market.open_market`, `market.read_table`, `market.write_file`, `market.place`):
financial data in plain Parquet files whose paths say what they hold.

    <root>/<table>/<YYYY-MM>.parquet            one month of every contract: bar, funding, universe_month and, each contract
                                                its own row group, kline, kline_flow, premium_index, index_price, metrics
    <root>/<table>/<YYYY-MM>/<symbol>.parquet   agg_trade, agg_trade_fill
    <root>/instrument.parquet                   contract terms, appended to
    <root>/lock                                 the import lock, unless TRADE_LOCKS names its place (`lock`)

There is no manifest: what the files hold is what the market holds, and the code that imports them is the record of
how they were made. One fact the rows cannot hold lies in the footer of a premium_index, index_price or metrics file: the
contracts asked for that no source gives a row of (`NONE`), unlike one never imported. A market day, written YYYY-MM-DD, names the market data through that day; reading at a market day reads
the rows of that day and before. A write goes to
a temporary file that the import sees as the file (`write_file`) until `place` renames it into position.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Literal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from engine.index_klines import SERIES
from market import schema
from market.sources import DAY, SETTLE_DAYS
from shared import clock, locks, paths, profiles
from shared.refusals import refuse


ROW_GROUP = 1_000_000  # rows per row group, fixed so the same rows give the same bytes however they were batched
DAY_REF = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
MONTH = re.compile(r"\d{4}-\d{2}\Z")
FOREVER = 2**63 - 1
type Rows = pa.Table | dict[str, np.ndarray]
NONE = b"none"  # the footer key of the contracts a month file was asked for in vain: a sorted JSON list (schema.Table.none)


@dataclass(frozen=True)
class Held:
    """What a pool table's month file says of one contract in its footer: rows, first and last time, nulls by nullable column."""
    rows: int = 0
    first: int | None = None
    last: int | None = None
    nulls: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class DataFile:
    """One file of a table: its path under the market directory and the [start_ms, end_ms) its rows lie in; of a pool table,
    one contract's part of a month file (`entries`), with what the footer said of it when it was listed (`held`)."""
    relative: str
    table: str
    symbol: str | None
    start_ms: int
    end_ms: int
    held: Held | None = None


@dataclass(frozen=True)
class Written:
    """A file written beside its place (`write_file`), and its place's stamp (`_stamp`) when the import read it."""
    relative: str
    temporary: str
    stamp: tuple[int, int, int] | None


@dataclass
class Market:
    """One opened market directory as one role."""

    root: Path
    role: str
    through: date | None = None  # a preliminary comparison's market: the day of its window's end (crosscheck.preliminary)
    locked: bool = False
    pending: dict[str, Written] = field(default_factory=dict, repr=False)  # written, not yet placed: an import reads them
    seen: dict[str, tuple[int, int, int] | None] = field(default_factory=dict, repr=False)  # read under the import lock

    @property
    def empty(self) -> bool:
        return not entries(self, "bar")


# Bytes on disk

def _sync(fd: int) -> None:
    # os.fsync on macOS leaves the data in the drive's cache; F_FULLFSYNC reaches the disk.
    if hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError:
            pass
    os.fsync(fd)


def _sync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        _sync(fd)
    finally:
        os.close(fd)


def _stamp(path: Path) -> tuple[int, int, int] | None:
    """A file's change stamp. The kernel sets ctime to now on every write, rename and attribute change, and no call
    sets it back: a file replaced or rewritten since has another. Not st_ino: Docker Desktop's bind mounts renumber an
    unchanged file (#5337)."""
    try:
        found = path.stat()
    except FileNotFoundError:
        return None
    return found.st_ctime_ns, found.st_mtime_ns, found.st_size


def file_bytes(market: Market, entry: DataFile) -> pa.Buffer:
    """A data file's bytes, memory-mapped: its pages are the page cache's, not the process's, and stay mapped while
    the buffer lives, even once the file is replaced. An import reads what it has written and not yet placed."""
    path = market.root / entry.relative
    if market.locked:
        market.seen.setdefault(entry.relative, _stamp(path))
    written = market.pending.get(entry.relative)
    return pa.memory_map(written.temporary if written is not None else str(path)).read_buffer()


def file_source(market: Market, entry: DataFile) -> pa.Buffer | str:
    """What a reader of some columns or row groups of a large file reads it from: its path, opened by the reader itself
    (mapping a whole month file costs more than the part read, measured), or under the import lock its bytes."""
    return file_bytes(market, entry) if market.locked or entry.relative in market.pending else str(market.root / entry.relative)


# Opening

def open_market(profile: dict, role: Literal["import", "reader"]) -> Market:
    if role not in ("import", "reader"):
        raise ValueError(f"role {role!r} is not import or reader")
    if not profile.get("root"):
        raise refuse("MARKET_UNREACHABLE", "the market profile names no market directory (root)")
    root = Path(profile["root"])
    if not root.is_dir():
        raise refuse("MARKET_UNREACHABLE", f"the market directory {root} does not exist", missing=(str(root),))
    through = profile.get("through")
    return Market(root=root, role=role, through=date.fromisoformat(through) if through else None)


# Paths

def relative_path(table: str, month: date | None, symbol: str | None = None) -> str:
    layout = schema.TABLES[table].layout
    if layout == "single":
        return f"{table}.parquet"
    return f"{table}/{month:%Y-%m}/{symbol}.parquet" if layout == "contract" else f"{table}/{month:%Y-%m}.parquet"


def data_file(table: str, month: date | None, symbol: str | None = None) -> DataFile:
    low, high = (clock.day_ms(month), clock.day_ms(clock.next_month(month))) if month is not None else (0, FOREVER)
    return DataFile(relative_path(table, month, symbol), table, symbol, low, high)


def _on_disk(market: Market, table: str, symbols: list[str] | None) -> Iterator[DataFile]:
    layout, folder = schema.TABLES[table].layout, market.root / table
    if layout == "single":
        if (market.root / f"{table}.parquet").is_file():
            yield data_file(table, None)
        return
    if not folder.is_dir():
        return
    for item in os.scandir(folder):
        name = item.name.removesuffix(".parquet") if layout != "contract" else item.name
        if not MONTH.fullmatch(name):
            continue
        month = date.fromisoformat(f"{name}-01")
        if layout != "contract":
            if item.name.endswith(".parquet") and item.is_file():  # not the directory an earlier version kept a month in
                yield data_file(table, month)
            continue
        for found in os.scandir(item.path):
            if found.name.endswith(".parquet") and not found.name.startswith("."):
                symbol = found.name.removesuffix(".parquet")
                if symbols is None or symbol in symbols:
                    yield data_file(table, month, symbol)


def month_files(market: Market, table: str, symbols: list[str] | None = None, start_ms: int | None = None,
                end_ms: int | None = None) -> list[DataFile]:
    """The files of `table` that may hold rows of the request, those the import has not placed yet included, in
    start order; a pool table's whole, unopened, whatever contracts they hold."""
    found = {entry.relative: entry for entry in _on_disk(market, table, symbols)}
    for relative in market.pending:
        if relative.startswith(f"{table}/") or relative == f"{table}.parquet":
            parts = relative.removesuffix(".parquet").split("/")
            month = date.fromisoformat(f"{parts[1]}-01") if len(parts) > 1 else None
            symbol = parts[2] if len(parts) > 2 else None
            if symbol is None or symbols is None or symbol in symbols:
                found[relative] = data_file(table, month, symbol)
    return sorted((entry for entry in found.values() if (start_ms is None or entry.end_ms > start_ms)
                   and (end_ms is None or entry.start_ms < end_ms)),
                  key=lambda entry: (entry.start_ms, entry.symbol or ""))


def entries(market: Market, table: str, symbols: list[str] | None = None, start_ms: int | None = None,
            end_ms: int | None = None) -> list[DataFile]:
    """`month_files`, but of a pool table one entry for each contract (of `symbols`) a file holds or names in NONE, from its
    footer. One contract's entries are disjoint in time, so for it this is time order."""
    found = month_files(market, table, symbols, start_ms, end_ms)
    if schema.TABLES[table].layout != "pool":
        return found
    return [replace(entry, symbol=symbol, held=held) for entry in found
            for symbol, (_, held) in sorted(_contracts(opened(file_source(market, entry), schema.TABLES[table]), schema.TABLES[table]).items())
            if symbols is None or symbol in symbols]


def _contracts(reader: pq.ParquetFile, table: schema.Table) -> dict[str, tuple[int | None, Held]]:
    """{contract: (its row group, None for one in NONE; what the footer says of it)} of a pool table's month file."""
    footer, names = reader.metadata, reader.schema_arrow
    symbol, time = names.get_field_index("symbol"), names.get_field_index(table.time)
    nullable = [(field.name, names.get_field_index(field.name)) for field in table.schema if field.nullable]
    found: dict[str, tuple[int | None, Held]] = {
        name: (None, Held(nulls=dict.fromkeys((item for item, _ in nullable), 0)))
        for name in json.loads((footer.metadata or {}).get(NONE, b"[]"))}
    for at in range(footer.num_row_groups):
        group = footer.row_group(at)
        own, times = group.column(symbol).statistics, group.column(time).statistics
        if own is None or not own.has_min_max or own.min != own.max or own.min in found or times is None or not times.has_min_max:
            raise refuse("CHECK_FAILED", f"row group {at} of a market file is not one contract's, each once")
        found[own.min] = at, Held(group.num_rows, times.min, times.max,
                                  {name: group.column(index).statistics.null_count for name, index in nullable})
    return found


# Market days

def parse_day(market_day: str) -> date | None:
    """The date a market day names; None when it is no day."""
    if not isinstance(market_day, str) or not DAY_REF.fullmatch(market_day):
        return None
    try:
        return date.fromisoformat(market_day)
    except ValueError:
        return None


def check_day(market_day) -> str:
    if parse_day(market_day) is None:
        raise refuse("MARKET_DAY_UNRESOLVED", f"{market_day!r} is not a resolved market day",
                     missing=(str(market_day),))
    return market_day


def last_time(market: Market, entry: DataFile, *, first: bool = False) -> int | None:
    """The latest value (`first`: the earliest) of the table's time column in a file (or its contract's part of one), from
    its footer's statistics; None with no rows."""
    if entry.held is not None:
        return entry.held.first if first else entry.held.last
    reader = pq.ParquetFile(pa.BufferReader(file_bytes(market, entry)))
    column = reader.schema_arrow.get_field_index(schema.TABLES[entry.table].time)
    found = [stats.min if first else stats.max for group in range(reader.num_row_groups)
             if (stats := reader.metadata.row_group(group).column(column).statistics) is not None and stats.has_min_max]
    return (min if first else max)(found, default=None)


def track_months(market: Market, market_day: str, table: str) -> list[tuple[str, str]]:
    """(YYYY-MM, symbol) of the months a contract table (agg_trade, metrics) holds a file of the contract for,
    among the files a read at `market_day` can see: the months an export finds that contract's rows in."""
    if schema.TABLES[table].layout not in ("contract", "pool"):
        raise ValueError(f"{table} is not a contract table")
    return [(f"{clock.ms_day(entry.start_ms):%Y-%m}", str(entry.symbol))
            for entry in entries(market, table, None, None, day_end(table, market_day))]


def last_day(market: Market, table: str) -> date | None:
    """The last day a table holds, read from the newest file's footer: imports write closed days whole."""
    for entry in reversed(entries(market, table)):
        moment = last_time(market, entry)
        if moment is not None:
            return clock.ms_day(moment)
    return None


def bar_months_through(market: Market) -> dict[date, date]:
    """{month: the first day it does not hold} of the bars."""
    found = {}
    for entry in entries(market, "bar"):
        moment = last_time(market, entry)
        if moment is not None:
            found[clock.ms_day(entry.start_ms)] = clock.ms_day(moment) + timedelta(days=1)
    return found


def followed_metrics(market: Market) -> dict[str, date]:
    """{contract: its last day} of the contracts whose metrics are followed, those holding a file in the table's newest
    month or the one before it (the newer may not have begun for every contract) that still trade after that day when
    it lies more than sources.SETTLE_DAYS before the bars' last: a delisted contract's metrics end with its trades. market.follow keeps each current, whichever import added it."""
    latest = pool_latest(market, "metrics")
    if not latest:
        return {}
    bars = last_day(market, "bar")
    # Within SETTLE_DAYS of the bars a contract's metrics may still be published: only later is a bar read.
    lagging = {symbol: day for symbol, day in latest.items()
               if bars is not None and day < bars - timedelta(days=SETTLE_DAYS)}
    traded = traded_after(market, lagging)
    return {symbol: day for symbol, day in latest.items() if symbol not in lagging or symbol in traded}


def traded_after(market: Market, days: dict[str, date]) -> set[str]:
    """The contracts of `days` ({contract: day}) holding a bar with volume (a LAST one, schema.BAR) after their day: Binance
    goes on giving a delisted contract's minutes, without volume."""
    if not days:
        return set()
    since = clock.day_ms(min(days.values()) + timedelta(days=1))
    found: set[str] = set()
    for entry in reversed(entries(market, "bar", None, since)):  # newest first: one still trading is found in its first file
        if not (left := sorted(set(days) - found)):
            break
        for batch in file_batches(file_source(market, entry), schema.BAR, left, since, None,
                                  ["symbol", "ts_open", "volume"]):
            last = pa.table(batch.filter(pc.greater(batch.column("volume"), 0))).group_by("symbol").aggregate(
                [("ts_open", "max")])
            found.update(symbol for symbol, moment in zip(last.column("symbol").to_pylist(),
                                                          last.column("ts_open_max").to_pylist(), strict=True)
                         if moment >= clock.day_ms(days[symbol] + timedelta(days=1)))
    return found


def _metrics_day(market: Market) -> date | None:
    """The last complete day of the followed metrics: the earliest of their contracts' last days, but of one more than
    SETTLE_DAYS behind the newest, whose archives have not come: it holds the market back no longer. Nor does a contract hold
    back a day before the eve of its first month as a member, the first market day whose members it is among (day_end),
    unless none followed is ever one."""
    followed = followed_metrics(market)
    since: dict[str, date] = {}
    for batch in read_table(market, None, "universe_month") if len(set(followed.values())) > 1 else ():
        for month, symbol in zip(batch.column("month").to_pylist(), batch.column("symbol").to_pylist(), strict=True):
            since.setdefault(symbol, month)  # in month order
    followed = {symbol: day for symbol, day in followed.items() if symbol in since} or followed
    newest = max(followed.values(), default=None)
    return newest and min(newest, *(late for symbol, day in followed.items() if (
        late := max(day, since.get(symbol, day) - timedelta(days=2))) >= newest - timedelta(days=SETTLE_DAYS)))


def pool_latest(market: Market, table: str) -> dict[str, date]:
    """{contract: its last day} of a pool table, by the table's newest month and the one before; empty before the first import."""
    held = month_files(market, table)
    since = clock.day_ms((clock.ms_day(held[-1].start_ms) - timedelta(days=1)).replace(day=1)) if held else 0
    return {str(entry.symbol): clock.ms_day(moment) for entry in entries(market, table, None, since)  # in month order
            if (moment := last_time(market, entry)) is not None}


def _pool_day(market: Market, table: str, bars: date) -> date | None:
    """The last day a table market.index_klines keeps holds: the newest any contract holds, but the day before the first one a
    contract it keeps (index_klines.due: a member of the month or one with klines in it) lacks while still trading, for
    SETTLE_DAYS. Never more than that before the `bars`' last day: a
    source that stopped holds nothing back for longer. None before the first import."""
    latest = pool_latest(market, table)
    if not latest:
        return None
    newest = max(latest.values())
    settled = newest - timedelta(days=SETTLE_DAYS)
    members = {month: {symbol for batch in read_table(market, None, "universe_month", None, clock.day_ms(month), clock.day_ms(month) + DAY)
                       for symbol in batch.column("symbol").to_pylist()}
               for month in {settled.replace(day=1), newest.replace(day=1)}}
    late = {}
    for month, names in members.items():
        klines = {str(entry.symbol): entry for entry in entries(market, "kline", None, clock.day_ms(month), clock.day_ms(month) + DAY)}
        for symbol in names | klines.keys():
            day = latest.get(symbol)
            if day is None:  # none yet: from its first klines, when it was listed within the month
                listed = last_time(market, klines[symbol], first=True) if symbol in klines else None
                day = (month if listed is None else clock.ms_day(listed)) - timedelta(days=1)
            if settled <= day < newest and (day + timedelta(days=1)).replace(day=1) == month:
                late[symbol] = day
    return max(min([newest, *(late[symbol] for symbol in traded_after(market, late))]), bars - timedelta(days=SETTLE_DAYS))


def latest_day(market: Market, asked: date | None = None) -> date | None:
    """The newest market day the market can name: the earliest of the last complete days of the bars, the followed
    metrics, the premium index and the index price. A month's last day waits for the next month's members, which its market day reads: named
    only once they stand, that market day's membership never changes. None with no bars. With `asked`, a day the bars and
    metrics alone show to be held is the answer itself, without opening the SERIES tables' files (#6458).
    A market with `through` holds that day too, whatever a series has published or the universe holds by then."""
    bars = last_day(market, "bar")
    if bars is None:
        return None
    metrics = _metrics_day(market)
    # No SERIES table holds the market back past SETTLE_DAYS before the bars (_pool_day), and a month's end only by one day.
    if asked is not None and asked < min(bars - timedelta(days=SETTLE_DAYS), metrics or bars):
        return asked
    day = min(day for day in (bars, metrics, *(_pool_day(market, table, bars) for table in SERIES)) if day is not None)
    after = day + timedelta(days=1)
    if after.day == 1 and not entries(market, "universe_month", None, clock.day_ms(after), clock.day_ms(clock.next_month(after))):
        day -= timedelta(days=1)
    return max(day, market.through or day)


def latest_market_day(market: Market) -> str | None:
    day = latest_day(market)
    return None if day is None else day.isoformat()


def resolve_day(market: Market, ref: str | None) -> str:
    if ref is None or ref in ("", "head"):
        market_day = latest_market_day(market)
        if market_day is None:
            raise refuse("MARKET_EMPTY", "the market holds no bars yet")
        return market_day
    day = parse_day(ref)
    if day is None:
        raise refuse("MARKET_DAY_UNRESOLVED", f"{ref!r} is not head or a market day (YYYY-MM-DD)", missing=(ref,))
    latest = latest_day(market, day)
    if latest is None or day > latest:
        raise refuse("MARKET_DAY_UNRESOLVED", f"{ref!r} is after the newest day this market holds, {latest}",
                     missing=(ref,))
    return ref


def files_digest(market: Market) -> str:
    """A digest every import that places a file changes: each file's path, size and modification time, but of a table with
    a file per contract and month only each month folder's modification time, which a file renamed into it (place) sets,
    as does one written there and not yet placed: on Docker Desktop the host is asked for each one's time."""
    held: list[list] = []
    for table, definition in sorted(schema.TABLES.items()):
        if definition.layout == "contract":
            held += [[table, folder.name, folder.stat().st_mtime_ns] for folder in sorted((market.root / table).glob("????-??"))]
        else:
            held += [[entry.relative, (stat := (market.root / entry.relative).stat()).st_size, stat.st_mtime_ns]
                     for entry in month_files(market, table)]
    return hashlib.sha256(json.dumps(held).encode()).hexdigest()


# Reading

def day_end(table: str, market_day: str) -> int:
    """The end of what a market day reads of a table: the rows of its last day and before; the universe's months through
    that of the day after it (a month's members depend only on the days before it, so the eve of a month covers its
    first day); the terms observed through the day after it (a day's data is imported the next day, its terms observed
    then)."""
    day = parse_day(market_day)
    if day is None:
        raise refuse("MARKET_DAY_UNRESOLVED", f"{market_day!r} is not a market day", missing=(str(market_day),))
    if table == "universe_month":
        return clock.day_ms(clock.next_month((day + timedelta(days=1)).replace(day=1)))
    return clock.day_ms(day) + (2 if table == "instrument" else 1) * DAY


def visible(table: str, market_day: str | None, end_ms: int | None) -> int | None:
    if market_day is None:
        return end_ms
    stop = day_end(table, market_day)
    return stop if end_ms is None else min(stop, end_ms)


def opened(data: pa.Buffer | str, table: schema.Table, columns: list[str] | None = None) -> pq.ParquetFile:
    """One data file (its bytes or its path), refused when it lacks one of its table's `columns` (by default every one)."""
    reader = pq.ParquetFile(data if isinstance(data, str) else pa.BufferReader(data))
    held = reader.schema_arrow.names
    if absent := [n for n in table.schema.names if n not in held and (columns is None or n in columns)]:
        raise refuse("CHECK_FAILED", f"a market file lacks its table's columns {absent} (an earlier version's file or a damaged one)",
                     missing=tuple(absent))
    return reader


def file_batches(data: pa.Buffer | str, table: schema.Table, symbols: list[str] | None = None, start_ms: int | None = None,
                 end_ms: int | None = None, columns: list[str] | None = None) -> Iterator[pa.RecordBatch]:
    """The rows of one data file (its bytes or its path) that fall in the request, row group by row group; `columns` (by
    default every one) includes those the request filters on."""
    reader = opened(data, table, columns)
    held = reader.schema_arrow.names
    names = sorted(set(symbols)) if symbols is not None else None
    wanted = pa.array(names, schema.STRING) if names is not None else None
    at, by = (reader.schema_arrow.get_field_index(name) for name in (table.time, "symbol"))
    for group in range(reader.num_row_groups):
        footer = reader.metadata.row_group(group)
        if names is not None:  # files of several contracts are sorted by symbol first: a row group holds a few, or one
            stats = footer.column(by).statistics
            if stats is not None and stats.has_min_max and not any(stats.min <= name <= stats.max for name in names):
                continue
        stats = footer.column(at).statistics
        if (stats is not None and stats.has_min_max and table.schema.field(table.time).type == schema.INT
                and ((start_ms is not None and stats.max < start_ms) or (end_ms is not None and stats.min >= end_ms))):
            continue
        batch = reader.read_row_group(group, columns=None if columns is None else [n for n in columns if n in held])
        keep = None
        if start_ms is not None or end_ms is not None:
            times = schema.time_values(table, batch.column(table.time))
            keep = pc.and_(pc.greater_equal(times, start_ms if start_ms is not None else -2**63),
                           pc.less(times, end_ms if end_ms is not None else FOREVER))
        if wanted is not None:
            member = pc.is_in(batch.column("symbol"), wanted)
            keep = member if keep is None else pc.and_(keep, member)
        if keep is not None:
            batch = batch.filter(keep)
        yield from batch.to_batches()


def month_rows(market: Market, table: str, month: date, symbols: Iterable[str]) -> dict[str, pa.Table]:
    """{contract: its rows, none for one it holds none of} of the pool table's `month`."""
    found: dict[str, list[pa.RecordBatch]] = {symbol: [] for symbol in symbols}
    for entry, batch in contract_batches(market, entries(market, table, list(found), clock.day_ms(month), clock.day_ms(clock.next_month(month)))):
        found[str(entry.symbol)].append(batch)
    return {symbol: pa.Table.from_batches(batches, schema.TABLES[table].schema) for symbol, batches in found.items()}


def contract_batches(market: Market, found: Iterable[DataFile], columns: list[str] | None = None) -> Iterator[tuple[DataFile, pa.RecordBatch]]:
    """Each batch of rows of the pool table's entries `found` with its entry, every month file opened once: from its own
    footer, since a file may have been replaced after `entries` read it."""
    months: dict[str, dict[str, DataFile]] = {}
    for entry in found:
        months.setdefault(entry.relative, {})[str(entry.symbol)] = entry
    for wanted in months.values():
        one = next(iter(wanted.values()))
        reader = opened(file_source(market, one), schema.TABLES[one.table])
        for symbol, (group, _) in _contracts(reader, schema.TABLES[one.table]).items():
            if group is not None and symbol in wanted:
                for batch in reader.read_row_group(group, columns=columns).to_batches():
                    yield wanted[symbol], batch


def read_table(market: Market, market_day: str | None, table: str, symbols: list[str] | None = None,
               start_ms: int | None = None, end_ms: int | None = None) -> Iterator[pa.RecordBatch]:
    """The rows of the request at `market_day` in key order; every row held with market_day None (an import's own reads)."""
    definition = schema.TABLES[table]
    end_ms = visible(table, market_day, end_ms)
    found = sorted(month_files(market, table, symbols, start_ms, end_ms),
                   key=lambda entry: (entry.symbol or "", entry.start_ms))
    if definition.key[:2] == ("symbol", definition.time) and (
            all(entry.symbol is not None for entry in found) or symbols is not None and len(set(symbols)) == 1):
        # One contract per file or read, disjoint intervals and a key of (symbol, time, ...): files in (symbol, start)
        # order are in key order. bar's key puts price_type before the time, so its files are gathered.
        for entry in found:
            yield from file_batches(file_bytes(market, entry), definition, symbols, start_ms, end_ms)
        return
    # Files holding several contracts: their filtered rows are gathered and sorted, so a caller narrows the
    # read by contract or time.
    rows = [batch for entry in found for batch in file_batches(
        file_bytes(market, entry), definition, symbols, start_ms, end_ms)]
    if rows:
        gathered = pa.Table.from_batches(rows, definition.schema)
        yield from gathered.sort_by([(name, "ascending") for name in definition.key]).to_batches()


def scan(market: Market, market_day: str | None, table: str, symbols: list[str] | None = None, start_ms: int | None = None,
         end_ms: int | None = None) -> Iterator[pa.RecordBatch]:
    """The rows read_table gives, file by file in start order and unsorted across contracts, so a caller
    that needs no key order (a count, a set of days, a digest per contract) holds one row group at a time."""
    definition = schema.TABLES[table]
    end_ms = visible(table, market_day, end_ms)
    for entry in month_files(market, table, symbols, start_ms, end_ms):
        yield from file_batches(file_bytes(market, entry), definition, symbols, start_ms, end_ms)


# Gathering and writing

class Basis:
    """What an import read of the market before it took the import lock, so that no download holds it: under the lock
    `stands` says whether all of it is still so. The rows themselves are not kept, only their digests."""

    def __init__(self, market: Market) -> None:
        self.market = market
        self.parts: list[tuple[Path, tuple[int, int, int] | None, Callable[[], Rows], bytes]] = []

    def read[T: (pa.Table, dict[str, np.ndarray])](self, table: str, month: date, rows: Callable[[], T]) -> T:
        """`rows()`, read from the month file of `table`."""
        path = self.market.root / relative_path(table, month)
        stamp = _stamp(path)
        found = rows()
        self.parts.append((path, stamp, rows, _digest(found)))
        return found

    def stands(self) -> bool:
        return all(_stamp(path) == stamp or _digest(rows()) == digest for path, stamp, rows, digest in self.parts)


def _digest(rows: Rows) -> bytes:
    found = hashlib.sha256()
    if isinstance(rows, pa.Table):
        rows = rows.combine_chunks()
        with pa.ipc.new_stream(pa.PythonFile(sink := io.BytesIO(), "w"), rows.schema) as stream:
            stream.write_table(rows)
        found.update(sink.getbuffer())
    else:
        for name in sorted(rows):
            found.update(np.ascontiguousarray(rows[name]))
    return found.digest()


@contextmanager
def lock(market: Market) -> Iterator[None]:
    """The import lock for the whole import: `<root>/lock`, or one in TRADE_LOCKS (shared.locks; compose's
    market-import, every import of whose market runs in its one container, since an flock on its bind mount of the
    market directory does not exclude, #5884). `place` checks its targets for a writer the lock does not reach. What a
    killed import left is removed; what this one leaves unplaced is removed at its end."""
    if market.role != "import":
        raise ValueError("only the import role takes the import lock")
    if market.locked:
        raise RuntimeError("this market already holds its import lock")
    handle = open(locks.place(market.root / "lock", "market"), "a+")  # noqa: SIM115 (closed by its owner)
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise refuse("CONCURRENT_IMPORT", f"another import holds the lock of {market.root}") from None
        for leftover in market.root.rglob(".*.tmp"):
            leftover.unlink(missing_ok=True)
        market.pending, market.seen = {}, {}
        market.locked = True
        yield
    finally:
        if market.locked:  # this import's, its workers' included
            for leftover in market.root.rglob(".*.tmp"):
                leftover.unlink(missing_ok=True)
        market.locked = False
        market.pending = {}
        handle.close()


def _held(market: Market) -> None:
    if not market.locked:
        raise RuntimeError("a market write needs the import lock (files.lock)")


@contextmanager
def _writing(market: Market, entry: DataFile) -> Iterator[tuple[pq.ParquetWriter, list[Written]]]:
    """(the writer of a file beside `entry`'s place, the Written of it once whole and synced)."""
    target = market.root / entry.relative
    if not target.parent.is_dir():
        target.parent.mkdir(parents=True, exist_ok=True)
        _sync_dir(target.parent.parent)
    stamp = market.seen[entry.relative] if entry.relative in market.seen else _stamp(target)
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=".", suffix=".tmp")
    os.close(descriptor)
    temporary = Path(name)
    written: list[Written] = []
    try:
        with pq.ParquetWriter(temporary, schema.TABLES[entry.table].schema, compression="zstd", compression_level=3,
                              write_statistics=True) as writer:
            yield writer, written
        with open(temporary, "rb") as handle:
            _sync(handle.fileno())
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    written.append(Written(entry.relative, str(temporary), stamp))
    market.pending[entry.relative] = written[0]


def _checked(entry: DataFile, symbol: str | None, batch: pa.RecordBatch, previous: pa.RecordBatch | None) -> pa.RecordBatch:
    """`batch` as rows of the file `entry`, of `symbol` alone when given, that follow `previous`; CHECK_FAILED otherwise."""
    table, definition = entry.table, schema.TABLES[entry.table]
    if (batch.schema.names, batch.schema.types) != (definition.schema.names, definition.schema.types):
        raise refuse("CHECK_FAILED",
                     f"{table} rows have columns {batch.schema.names} {batch.schema.types}, "
                     f"the table has {definition.schema.names} {definition.schema.types}", missing=(table,))
    batch = pa.RecordBatch.from_arrays(batch.columns, schema=definition.schema)
    schema.check_rows(table, definition, batch, symbol, entry.start_ms, entry.end_ms)
    bad = schema.first_out_of_order(previous, batch, definition.key)
    if bad is not None:
        key = {name: batch.column(name)[bad].as_py() for name in definition.key}
        raise refuse("CHECK_FAILED",
                     f"{table} row {key} does not follow the row before it in key order", missing=(table,))
    return batch


def contract_rows(table: str, month: date, symbol: str, batches: Iterable[pa.RecordBatch]) -> pa.Table:
    """One contract's rows of a pool table's month in one piece, every row checked: a contract whose rows fail is refused
    here, before the month file of all of them is written (write_contracts)."""
    entry, rows, previous = data_file(table, month), [], None
    for batch in batches:
        if (batch := _checked(entry, symbol, batch, previous)).num_rows:
            previous = batch
            rows.append(batch)
    return pa.Table.from_batches(rows, schema.TABLES[table].schema).combine_chunks()


def write_contracts(market: Market, table: str, month: date, rows: Mapping[str, pa.Table | Callable[[pa.Table], pa.Table]],
                    only: Collection[str] | None = None) -> Written:
    """A pool table's file of `month` written beside its place with the contracts of `rows` (contract_rows, or a function of
    the rows it held, called as its turn comes so that one contract's are merged at a time) in place of what
    it held of them, and every other's (of `only`, when given) as it was. A contract given no rows is named in NONE where
    its table has it, else left out. The import reads it as that file from now on; `place` puts it there."""
    _held(market)
    definition, entry = schema.TABLES[table], data_file(table, month)
    held: dict[str, tuple[int | None, Held]] = {}
    if entry.relative in market.pending or (market.root / entry.relative).is_file():
        reader = opened(file_bytes(market, entry), definition)
        held = {symbol: found for symbol, found in _contracts(reader, definition).items()
                if symbol in rows or only is None or symbol in only}
    none = []
    with _writing(market, entry) as (writer, written):
        for symbol in sorted({*held, *rows}):
            own = rows.get(symbol)
            if not isinstance(own, pa.Table):
                group = held[symbol][0] if symbol in held else None
                stored = definition.schema.empty_table() if group is None else reader.read_row_group(group)
                own = stored if own is None else own(stored)
            if not own.num_rows:
                none += [symbol] if definition.none else []
            else:
                writer.write_table(pa.Table.from_batches([_checked(entry, symbol, own.combine_chunks().to_batches()[0], None)]),
                                   row_group_size=own.num_rows)
        if none:
            writer.add_key_value_metadata({NONE: json.dumps(none)})
    return written[0]


def write_file(market: Market, table: str, month: date | None, symbol: str | None,
               batches: Iterable[pa.RecordBatch]) -> Written:
    """The table's whole file of `month` (and `symbol`) written beside its place, every row checked; of a pool table, the
    month's with `symbol`'s rows (write_contracts). The import reads it as that file from now on; `place` puts it there."""
    _held(market)
    definition, entry = schema.TABLES[table], data_file(table, month, symbol)
    if definition.layout == "pool":
        assert month is not None and symbol is not None
        return write_contracts(market, table, month, {symbol: contract_rows(table, month, symbol, batches)})
    previous, size = None, 0
    pending: list[pa.RecordBatch] = []
    with _writing(market, entry) as (writer, written):
        def flush(rows: int) -> None:
            nonlocal pending, size
            gathered = pa.Table.from_batches(pending, definition.schema).combine_chunks()
            writer.write_table(gathered.slice(0, rows), row_group_size=ROW_GROUP)
            pending = gathered.slice(rows).to_batches()
            size -= rows

        for batch in batches:
            if (batch := _checked(entry, symbol, batch, previous)).num_rows:
                previous = batch
                pending.append(batch)
                size += batch.num_rows
            while size >= ROW_GROUP:
                flush(ROW_GROUP)
        if size:
            flush(size)
    return written[0]


def place(market: Market, written: Iterable[Written]) -> None:
    """Rename written files into position in the order given: an import crashing between two renames has moved the
    market's newest day no further than its data. A place changed since the import read it was written by someone the
    lock does not reach (fcntl does not cross from the host into the container): CONCURRENT_IMPORT, nothing placed."""
    _held(market)
    items = list(written)
    for item in items:
        if _stamp(market.root / item.relative) != item.stamp:
            raise refuse("CONCURRENT_IMPORT", f"{item.relative} changed under this import", missing=(item.relative,))
    for item in items:
        target = market.root / item.relative
        os.replace(item.temporary, target)
        _sync_dir(target.parent)
        market.pending.pop(item.relative, None)
        market.seen[item.relative] = _stamp(target)


def data_tests(market: Market, rule: str) -> list[str]:
    """The three member and terms checks a bar import must leave standing, the newest members recorded under the
    universe rule `rule`; the names of those it fails."""
    months = pa.Table.from_batches(list(read_table(market, None, "universe_month")), schema.TABLES["universe_month"].schema)
    if not months.num_rows:
        return []
    failed = []
    latest = pc.max(months.column("month")).as_py()
    newest = months.filter(pc.equal(months.column("month"), pa.scalar(latest, pa.date32())))
    members = sorted(set(newest.column("symbol").to_pylist()))
    eve = clock.day_ms(latest) - DAY
    traded = set()
    for batch in read_table(market, None, "bar", members, eve, eve + DAY):
        minute = pa.array(batch.column("ts_open").to_numpy(zero_copy_only=False) % 60_000 == 0)
        last = batch.filter(pc.and_(pc.and_(pc.equal(batch.column("price_type"), "LAST"),
                                            pc.greater(batch.column("volume"), 0)), minute))
        traded.update(last.column("symbol").to_pylist())
    # Counted by rows: a member listed under two rules is two rows and one traded symbol, and fails.
    rows = newest.column("symbol").to_pylist()
    if len(rows) != len({symbol for symbol in rows if symbol in traded}):
        failed.append("universe_members_traded_on_the_eve")
    # A member's terms are stored, or computed from its stored minutes (market.instrument.inferred): it has LAST bars
    # on the eve of a month it is a member of.
    untermed = set(months.column("symbol").to_pylist())
    for batch in read_table(market, None, "instrument", sorted(untermed)):
        untermed -= set(batch.column("symbol").to_pylist())
    for month in sorted({month for month, symbol in zip(months.column("month").to_pylist(),
                                                         months.column("symbol").to_pylist(), strict=True)
                         if symbol in untermed}):
        at = clock.day_ms(month) - DAY
        for batch in read_table(market, None, "bar", sorted(untermed), at, at + DAY):
            untermed -= set(batch.filter(pc.equal(batch.column("price_type"), "LAST")).column("symbol").to_pylist())
    if untermed:
        failed.append("universe_members_have_terms")
    if set(newest.column("universe_rule").to_pylist()) != {rule}:
        failed.append("universe_rule_is_recorded")
    return failed


# The version line whose cutover builds every deployment's market directory anew, whatever its universe rule: raised to
# a new line whose import stores months a market already holds differently (#5095: v0.7 stitches 1-minute klines from
# both archives with REST settling them, #5091 and #5096). A deployment that skips this line keeps its market.
REBUILT_LINE = "v0.7"


def recorded_rules(root: Path) -> set[str]:
    """The universe rules the market directory `root` recorded its monthly members under (none while it has none), read
    without a profile or the lock: a deployment's cutover asks before it archives a directory of another rule."""
    return {rule for path in sorted((root / "universe_month").glob("*.parquet"))
            for rule in pq.read_table(path, columns=["universe_rule"]).column("universe_rule").to_pylist()}


def stale(root: Path, rule: str, line: str) -> bool:
    """Whether a cutover into version line `line`, whose universe rule is `rule`, builds the market directory `root`
    anew: its members were recorded under another rule, or `line` is REBUILT_LINE and it holds members or bars (a
    market of one bar month records no members yet, #5125)."""
    recorded = recorded_rules(root)
    return bool(recorded - {rule}) or (line == REBUILT_LINE and (bool(recorded) or any((root / "bar").glob("*.parquet"))))


def retired(root: Path) -> list[Path]:
    """What the market directory `root` holds that this version neither reads nor writes, which a cutover that keeps the
    directory archives (deploy/generation.py): a table an earlier version stored, or stored as a directory a month where
    this one keeps a file, then whole: two tables' month directories have the same names."""
    kept = {*schema.TABLES, "instrument.parquet", "lock"}
    return [child for child in sorted(root.iterdir()) if not child.name.startswith(".")
            and (child.name not in kept or restored(child))]


def restored(folder: Path) -> bool:
    """Whether `folder` is a table this version still stores, as an earlier one did: archived, market import builds it anew."""
    return (folder.name in schema.TABLES and schema.TABLES[folder.name].layout == "pool" and folder.is_dir()
            and any(MONTH.fullmatch(item.name) and item.is_dir() for item in folder.iterdir()))


# A new market


def init_market(name: str, root: Path, kind: str) -> dict:
    """An empty market directory (its lock alone: the first import writes the first file) and its profile
    {name, holds: market, kind, root} in the profile directory."""
    if not isinstance(name, str) or not profiles.NAME.fullmatch(name) or kind not in profiles.KINDS:
        raise refuse("INVALID_NAME", "the profile name or kind is malformed", missing=(str(name), str(kind)))
    root = Path(root).expanduser().absolute()
    path = profiles.new_file(name)
    markets = [value for value in profiles.entries().values() if value.get("holds") == "market"]
    active = [value for value in markets if value.get("kind") == "active" and value.get("root")]
    if kind == "active" and active:
        raise refuse("MARKET_EXISTS", "an active market directory already exists; there is only one",
                     missing=(active[0]["root"],))
    if kind == "active" and (paths.inside(root, paths.REPOSITORY) or paths.is_temporary(root)):
        raise refuse("ISOLATION_BREACH",
                     "the active market directory lies outside the source checkout and temporary roots",
                     missing=(str(root),))
    if kind != "active" and any(paths.inside(root, Path(value["root"])) for value in active):
        raise refuse("ISOLATION_BREACH", f"{root} is the active market's directory; use another",
                     missing=(str(root),))
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise refuse("MARKET_EXISTS", f"{root} is not an empty directory", missing=(str(root),))
    try:
        root.mkdir(parents=True, exist_ok=True)
    except (FileExistsError, NotADirectoryError):
        raise refuse("MARKET_EXISTS", f"{root} or a parent is a file or a broken link", missing=(str(root),)) from None
    (root / "lock").touch()
    _sync_dir(root)
    profile = {"name": name, "holds": "market", "kind": kind, "root": str(root)}
    profiles.private_write(path, profile)
    return {**profile, "profile": str(path)}
