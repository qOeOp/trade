"""A preliminary comparison's market (user 2026-11-17, 「加初步对账」): the market with the minutes Binance has not
archived yet read from its public REST endpoints, as a working copy (`working`).

`overlay` makes a new market directory. Contract terms, members, bars, funding and the older months of the other tables are links
to the market's own files; Binance's klines, what it gives with them (market.kline_flow) and, for a source that read them, metrics
and the index klines' closes are, from SEARCH_MS before the window on, files of the run's contracts alone (`_own`). The months the
window reaches past what the market holds are rewritten there: their stored rows and, after each contract's last stored minute,
kline of each interval it holds, settlement, metrics or index kline row, the REST rows up to the window's end (market.sources:
klines and markPriceKlines, fundingRate; market.metrics: futures/data; market.index_klines: premiumIndexKlines and indexPriceKlines). The months' members the market lacks yet come from REST too (`_members`). Nothing reaches the market directory: every file written lies under the
new directory, and a link is replaced, never written through. `working` removes that directory with its comparison. A comparison on it is labelled preliminary
(`data_source` rest) wherever it is shown; the comparison on the archive stays the one that counts.

The requests are paced to leave open runs on the same IP their room (market.sources, _hourly_reads_left), and the first
refusal by Binance's limits (HTTP 403, 418, 429 or 451) ends the comparison instead of being waited out.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
import json
import os
from pathlib import Path
import shutil
import time

import pyarrow as pa
import pyarrow.compute as pc

from crosscheck.rerun import market_place
from engine.config import METRICS_RHYTHMS, MINUTE_NS, utc_text
from engine.index_klines import STEP_NS, VISIBLE_NS
from market import files, index_klines, kline_flow, klines, metrics as stored_metrics, schema, series, sources, store, universe
from market.sources import DAY, MINUTE
from shared import clock

MS = 1_000_000
LINKED = ("instrument", "universe_month", "bar", "funding")
SEARCH_MS = 32 * DAY  # how far before the window a contract's last settlement, metrics or index kline row is looked for


@contextmanager
def working(output: Path) -> Iterator[Path]:
    """The market's place (crosscheck.rerun.market_place), removed when the comparison ends. A killed one leaves it to paper.comparisons.Keeper, or to the next of
    the same `output`."""
    root = market_place(output)
    shutil.rmtree(root, ignore_errors=True)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _link(real: files.Market, root: Path, table: str) -> None:
    """Link each file of `table` into `root`, in directories of its own: a write there replaces
    the link."""
    for entry in files.month_files(real, table):
        target = root / entry.relative
        target.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(real.root / entry.relative, target)


def _own(real: files.Market, copy: files.Market, table: str, symbols: list[str], since: int) -> None:
    """Each month file of the pool `table` ending after `since` with the rows of `symbols` alone, the others linked: the real
    one is replaced whenever market import writes any contract, and this one is read again after minutes of requests."""
    written = []
    for entry in files.month_files(real, table):
        if entry.end_ms <= since:
            (copy.root / entry.relative).parent.mkdir(parents=True, exist_ok=True)
            os.symlink(real.root / entry.relative, copy.root / entry.relative)
            continue
        month = clock.ms_day(entry.start_ms)
        held = [str(found.symbol) for found in files.entries(real, table, symbols, entry.start_ms, entry.end_ms)]
        if held:
            written.append(files.write_contracts(copy, table, month, files.month_rows(real, table, month, held)))
    files.place(copy, written)


def _by_month(rows: Iterable[tuple], at: Callable[[tuple], int]) -> dict[date, list[tuple]]:
    found: dict[date, list[tuple]] = {}
    for row in rows:
        found.setdefault(clock.ms_day(at(row)).replace(day=1), []).append(row)
    return found


def _last(market: files.Market, table: str, symbol: str, column: str, low: int, high: int,
          price_type: str | None = None) -> int | None:
    """The latest `column` value of `symbol`'s rows in [low, high), of `price_type` for bars."""
    last = None
    for batch in files.read_table(market, None, table, [symbol], low, high):
        if price_type is not None:
            batch = batch.filter(pc.equal(batch.column("price_type"), price_type))
        if batch.num_rows:
            found = pc.max(batch.column(column)).as_py()
            last = found if last is None else max(last, found)
    return last


def _sorted(table: str, batches: list[pa.RecordBatch]) -> list[pa.RecordBatch]:
    definition = schema.TABLES[table]
    rows = pa.Table.from_batches(batches, definition.schema)
    return rows.sort_by([(name, "ascending") for name in definition.key]).combine_chunks().to_batches()


def _whole(market: files.Market, table: str, month: date, new: list[pa.RecordBatch]) -> files.Written:
    """The month's file of `table` again: its stored rows and the new ones."""
    entry = files.data_file(table, month)
    stored = list(files.read_table(market, None, table, None, entry.start_ms, entry.end_ms))
    return files.write_file(market, table, month, None, _sorted(table, [*stored, *new]))


def _pool(market: files.Market, symbols: list[str], new: Mapping[tuple[str, date], dict[str, list[pa.RecordBatch]]]) -> list[files.Written]:
    """Each pool table's month again, once: the stored rows and the `new` ones of the run's contracts, no other's."""
    return [files.write_contracts(market, table, month, {
        symbol: files.contract_rows(table, month, symbol, _sorted(table, [*stored.to_batches(), *own[symbol]]))
        for symbol, stored in files.month_rows(market, table, month, own).items()}, only=symbols) for (table, month), own in sorted(new.items())]


def _bars(market: files.Market, symbols: Iterable[str], start: int, end: int, fetched: dict) -> list[files.Written]:
    new: dict[date, list[pa.RecordBatch]] = {}
    for symbol in symbols:
        for price_type in series.PRICE_TYPES:
            last = _last(market, "bar", symbol, "ts_open", start, end, price_type)
            low = start if last is None else last + MINUTE
            rows = sources.rest_klines(price_type, symbol, "1m", low, end, patient=False) if low < end else []
            fetched.setdefault(symbol, {})[price_type] = {"from": utc_text(low * MS) if rows else None,
                                                          "bars": len(rows)}
            for month, part in _by_month(rows, lambda row: row[0]).items():
                bars, _ = store.bar_rows(series.rows_table(part), symbol, price_type)
                new.setdefault(month, []).append(store.bar_batch(symbol, price_type, bars))
    return [_whole(market, "bar", month, batches) for month, batches in sorted(new.items())]


def _klines(market: files.Market, symbols: Iterable[str], intervals: list[str], start: int, end: int,
            fetched: dict, new: dict) -> None:
    """Each contract's klines of each of `intervals` the market holds of it near the window, after its last stored one:
    an interval it holds none of stays missing, and the replay refuses it as on the archive (KLINE_INTERVAL_NOT_HELD).
    With them their trades and taker buys after the last stored, where it holds any near the window. Into `new` (_pool)."""

    def last(table: str, symbol: str) -> dict[str, int]:
        found: dict[str, int] = {}
        for batch in files.read_table(market, None, table, [symbol], start - SEARCH_MS, end):
            for interval, at in zip(*klines._latest(batch), strict=True):
                if interval in intervals:
                    found[interval] = max(found.get(interval, at), at)
        return found
    for symbol in symbols:
        latest, flowed = last("kline", symbol), last("kline_flow", symbol)
        for interval in sorted(latest, key=schema.KLINE_INTERVALS.__getitem__):
            step = schema.KLINE_INTERVALS[interval]
            after, high = latest[interval], end // step * step
            low = min(after, flowed.get(interval, after)) + step  # the market may hold klines newer than these rows
            rows = sources.rest_klines("LAST", symbol, interval, low, high, patient=False) if low < high else []
            fetched.setdefault(symbol, {}).setdefault("klines", {})[interval] = sum(row[0] > after for row in rows)
            for month, part in _by_month(rows, lambda row: row[0]).items():
                if fresh := [row for row in part if row[0] > after]:
                    bars, _ = store.bar_rows(series.rows_table(fresh), symbol, "LAST")
                    new.setdefault(("kline", month), {}).setdefault(symbol, []).extend(klines._rows(symbol, interval, bars).to_batches())
                if own := [row for row in part if row[0] > flowed.get(interval, high)]:
                    new.setdefault(("kline_flow", month), {}).setdefault(symbol, []).extend(kline_flow.rows_of(
                        series.rows_table(own, kline_flow.SOURCE_SCHEMA), symbol, interval).to_batches())


def _funding(market: files.Market, symbols: list[str], start: int, end: int, fetched: dict) -> list[files.Written]:
    last_by = {symbol: _last(market, "funding", symbol, "funding_time", start - SEARCH_MS, end) for symbol in symbols}
    lows = {symbol: start if last is None else last + 1 for symbol, last in last_by.items()}
    need = sorted((low, symbol) for symbol, low in lows.items() if low < end)
    # One symbol-less page holds ~1 eight-hour settlement across ~822 contracts; split long-tail outliers onto
    # per-symbol rest_funding and sweep the remaining bulk only when that costs fewer requests.
    slot_ms = 8 * 60 * MINUTE
    split = min(range(len(need) + 1),
                key=lambda k: (k + (max(1, (end - need[k][0] + slot_ms - 1) // slot_ms) if k < len(need) else 0), -k))
    by_symbol = sources.rest_funding_all(need[split][0], end, patient=False) if split < len(need) else {}
    for low, symbol in need[:split]:
        by_symbol[symbol] = sources.rest_funding(symbol, low, end, patient=False)
    new: dict[date, list[tuple]] = {}
    for symbol in symbols:
        last, low = last_by[symbol], lows[symbol]
        rows = [(at, rate) for at, rate in by_symbol.get(symbol, ())
                if at >= low and (last is None or store.funding_slot(at) != store.funding_slot(last))] if low < end else []
        fetched.setdefault(symbol, {})["funding"] = len(rows)
        for month, part in _by_month([(symbol, at, rate) for at, rate in rows], lambda row: row[1]).items():
            new.setdefault(month, []).extend(part)
    return [_whole(market, "funding", month, [store.funding_batch(sorted(rows))])
            for month, rows in sorted(new.items())]


def _hourly_reads_left() -> float:
    """The seconds left of the minutes in which open runs on several hundred contracts take all of futures/data's requests
    in 5 minutes for the hour's row (engine.metrics, from 4 minutes after it until its delivery) and of the 5 minutes
    before, whose requests still count then; not above 0 outside them. A run on the 5-minute rhythm has no such pause:
    beside one on over 125 contracts a comparison may still meet the limit."""
    rhythm = METRICS_RHYTHMS["1-HOUR"]
    now = time.time_ns() % rhythm.period_ns
    return (rhythm.offset_ns + rhythm.visible_ns - now) / 1e9 if now >= rhythm.offset_ns - 2 * MINUTE_NS else 0


def _metrics(market: files.Market, symbols: list[str], start: int, end: int, fetched: dict, new: dict, wait: bool) -> None:
    """The metrics of the contracts not `fetched` yet: up to the minutes of _hourly_reads_left, or past them (`wait`). Into `new` (_pool)."""
    for symbol in symbols:
        if "metrics" in fetched.get(symbol, {}):
            continue
        if not wait and _hourly_reads_left() > 0:
            break
        last = _last(market, "metrics", symbol, "create_time", start - SEARCH_MS, end)
        low = start - start % stored_metrics.STEP if last is None else last + stored_metrics.STEP
        if wait and low < end and (left := _hourly_reads_left()) > 0:
            time.sleep(left)
        rows = stored_metrics.rest_metrics(symbol, low, end, patient=False) if low < end else []
        fetched.setdefault(symbol, {})["metrics"] = len(rows)
        # A month REST gives no row of is named absent (files.NONE): a replay runs through a contract without metrics.
        months: dict[date, list[tuple]] = {clock.ms_day(at).replace(day=1): [] for at in (*range(low, end, DAY), end - 1) if low < end}
        for month, part in sorted({**months, **_by_month(rows, lambda row: row[1])}.items()):
            new.setdefault(("metrics", month), {}).setdefault(symbol, []).append(stored_metrics.batch(part))


def _index_klines(market: files.Market, table: str, symbols: Iterable[str], start: int, end: int, fetched: dict, new: dict) -> None:
    """Each contract's closes of `table` after its last stored one that reach a source before `end`: by then each has settled. Into `new` (_pool)."""
    step = STEP_NS // MS
    end -= (STEP_NS + VISIBLE_NS) // MS
    for symbol in symbols:
        last = _last(market, table, symbol, "ts_open", start - SEARCH_MS, end)
        low = start - start % step if last is None else last + step
        opens, closes = index_klines.rest_rows(table, symbol, low, end)
        fetched.setdefault(symbol, {})[table] = len(opens)
        months = {clock.ms_day(at).replace(day=1) for at in (*range(low, end, DAY), end - 1) if low < end}
        for month in sorted(months):  # also one REST gives no row of: a replay runs through missing days, not a missing month
            inside = (opens >= clock.day_ms(month)) & (opens < clock.day_ms(clock.next_month(month)))
            new.setdefault((table, month), {}).setdefault(symbol, []).extend(
                index_klines.rows_of(table, symbol, (opens[inside], closes[inside])).to_batches())


def _members(market: files.Market, symbols: list[str], start: int, end: int) -> list[files.Written]:
    """The universe of each month of the window after the last the market holds, of `symbols` alone: what the run itself reads
    (universe.month_file) and the import computes later (#6554). None where the market holds no month: its replay refuses."""
    held = files.entries(market, "universe_month")
    month, written = clock.ms_day(start).replace(day=1), []
    while held and clock.day_ms(month) < end:
        if month > clock.ms_day(held[-1].start_ms):
            # BTCUSDT too: a month without a member would count as one the market lacks.
            data = universe.month_file(sorted({*symbols, "BTCUSDT"}), f"{month:%Y-%m}", end * MS)
            assert data is not None  # its eve is over
            written.append(store._members_file(market, month, json.loads(data)["members"]))
        month = clock.next_month(month)
    return written


def overlay(market: dict, symbols: list[str], start: int, end: int, received: Collection[str], root: Path,
            intervals: tuple[str, ...] = ()) -> tuple[dict, dict]:
    """(the market profile of a new directory `root`, what REST added): the market's files linked, and the bars
    (LAST and MARK), the klines of `intervals` (Binance's names) held near the window, funding and the tables of `received` (crosscheck.fed.VALUES: what the run's source received) of `symbols` from each one's last stored row to `end`
    (ns) read from public REST, from `start` (ns) where it stores none."""
    real = files.open_market(market, "reader")
    root.mkdir(mode=0o700)
    for table in LINKED:
        _link(real, root, table)
    copy = files.open_market({"root": str(root)}, "import")
    low, high = start // MS - start // MS % MINUTE, end // MS
    fetched: dict[str, dict] = {}
    with files.lock(copy):
        for table in ("kline", "kline_flow", *received):
            _own(real, copy, table, symbols, low - SEARCH_MS)
        written = _members(copy, symbols, low, high) + _funding(copy, symbols, low, high, fetched)
        new: dict[tuple[str, date], dict[str, list[pa.RecordBatch]]] = {}

        def in_turn() -> Iterable[str]:
            """The contracts, before each the metrics that may be read by then: an hourly run's minutes go to the other reads."""
            for symbol in symbols:
                if "metrics" in received:
                    _metrics(copy, symbols, low, high, fetched, new, wait=False)
                yield symbol
        _klines(copy, in_turn(), list(intervals), low, high, fetched, new)
        for table in received:
            if table != "metrics":
                _index_klines(copy, table, in_turn(), low, high, fetched, new)
        bars = _bars(copy, in_turn(), low, high, fetched)
        if "metrics" in received:
            _metrics(copy, symbols, low, high, fetched, new, wait=True)
        written += _pool(copy, symbols, new) + bars  # placed last: the newest day comes from them
        for item in written:
            if not Path(item.temporary).resolve().is_relative_to(root.resolve()):
                raise AssertionError(f"{item.temporary} lies outside the preliminary market")
        files.place(copy, written)
    profile = {**market, "name": f"{market.get('name') or 'market'}-rest", "kind": "temporary", "root": str(root),
               # Not files.latest_day: just after midnight the index klines read so far close on the day before (#6552).
               "through": utc_text(end - 1)[:10]}
    return profile, {"data_source": "rest", "market_day": files.latest_market_day(real), "until": utc_text(end),
                     "fetched": fetched}
