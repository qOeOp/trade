"""What Binance gives with each stored kline besides its prices and volume (`kline_flow`,
docs/plans/kline-taker-flow-20261224.zh.md): its trade count, quote volume, and the base and quote volume of its taker
buys.

A row is taken only from a source row that is the stored kline: equal open, high, low, close and volume, and no more
taker buys than volume. The monthly archive is read first, then the daily archives and public REST for the klines it
does not give so. A kline no source gives so stays without its row, its interval named in `refused`; the klines and every
replay that does not ask for these rows are untouched.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
import functools
from pathlib import Path
import time

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from market import files, schema, series, sources, store
from shared import clock
from shared.errors import Refusal

SECONDS = 3600  # of one backfill: market.follow's next round, hourly while any is left, starts with the bars
VALUES = schema.KLINE_FLOW.schema.names[3:]
# What a source gives in another shape or scale is not that kline's: the next source is asked.
UNSOUND = ("SOURCE_SHAPE", "SCALE_LOSS", "SCALE_RANGE")
# The columns of a source row, in its order.
SOURCE_SCHEMA = pa.schema([*series.KLINE_SCHEMA, *((name, pa.string()) for name in sources.KLINE_COLUMNS[7:11])])


def due(market: files.Market, month: date) -> dict[str, list[str]]:
    """{contract: intervals} of `month` holding klines without their row here."""
    low, high = clock.day_ms(month), clock.day_ms(clock.next_month(month))
    stored, flow = ({str(entry.symbol): entry for entry in files.entries(market, name, None, low, high)} for name in ("kline", "kline_flow"))

    def rows(entry: files.DataFile | None) -> int:
        return entry.held.rows if entry is not None and entry.held is not None else 0
    # Every row here is a kline's: as many rows are the same rows.
    behind = [symbol for symbol, entry in stored.items() if rows(entry) != rows(flow.get(symbol))]

    def counts(own: dict[str, files.DataFile]) -> dict[str, dict[str, int]]:
        found: dict[str, dict[str, int]] = {}
        for entry, batch in files.contract_batches(market, [own[symbol] for symbol in behind if symbol in own], ["interval"]):
            for item in pc.value_counts(batch.column("interval")).to_pylist():
                counted = found.setdefault(str(entry.symbol), {})
                counted[item["values"]] = counted.get(item["values"], 0) + item["counts"]
        return found
    held, had = counts(stored), counts(flow)
    return {symbol: [name for name, count in held[symbol].items() if had.get(symbol, {}).get(name, 0) != count] for symbol in behind if symbol in held}


def stored(market: files.Market, market_day: str, symbol: str, end_ms: int, start_ms: int | None = None) -> dict[str, pa.Table]:
    """Per interval, the rows of the klines of `symbol` that open before `end_ms` at the market day, in open order;
    `start_ms`: none opens before it."""
    batches = list(files.read_table(market, market_day, "kline_flow", [symbol], start_ms, end_ms))
    rows = pa.Table.from_batches(batches, schema.KLINE_FLOW.schema)
    return {interval: rows.filter(pc.equal(rows.column("interval"), interval)).sort_by("ts_open")
            for interval in pc.unique(rows.column("interval")).to_pylist()}


@dataclass(frozen=True)
class Gathered:
    """The rows the sources give of one contract's klines of a month that kline_flow lacks, not yet written."""
    rows: pa.Table
    report: dict  # {rows, quote_outside (quote volumes outside their kline's volume at its low and high, stored as given),
    #               refused {interval: why some of its klines have no source}}
    basis: files.Basis


def gather(market: files.Market, month: date, cache: Path, symbol: str, intervals: list[str], log) -> Gathered:
    """The sources read before the market's import lock is taken, so that other imports wait for the write only (`write`)."""
    basis = files.Basis(market)

    def held(table: str) -> pa.Table:
        return basis.read(table, month, lambda: files.month_rows(market, table, month, [symbol])[symbol])
    report, rows = _gathered([held("kline"), held("kline_flow")], month, cache, symbol, intervals, log)
    return Gathered(files.contract_rows("kline_flow", month, symbol, _in_order([rows]).to_batches()), report, basis)


def write(market: files.Market, month: date, found: dict[str, Gathered]) -> list[str]:
    """Add what was gathered of each contract to the month's file, all at once under the import lock; the contracts left
    out, whose klines or rows another import changed meanwhile."""
    found = {symbol: own for symbol, own in found.items() if own.rows.num_rows}
    if not found:
        return []
    with files.lock(market):
        moved = [symbol for symbol, own in found.items() if not own.basis.stands()]
        rows = {symbol: functools.partial(_with, own.rows) for symbol, own in found.items() if symbol not in moved}
        if rows:
            files.place(market, [files.write_contracts(market, "kline_flow", month, rows)])
    return moved


def _with(rows: pa.Table, stored: pa.Table) -> pa.Table:
    return _in_order([stored, rows])


def _in_order(tables: list[pa.Table]) -> pa.Table:
    return pa.concat_tables(tables).sort_by([(name, "ascending") for name in schema.KLINE_FLOW.key]).combine_chunks()


def import_month(market: files.Market, month: date, cache: Path, wanted: dict[str, list[str]], log) -> dict[str, dict]:
    """{contract: Gathered.report} of the `wanted` {contract: intervals} once written. A refused contract keeps its klines
    without: market.follow asks again; so do all when the month cannot be written."""
    reports, left = {}, list(wanted)

    def refused(symbol: str, exc: Refusal) -> None:
        reports[symbol] = {"rows": 0, "quote_outside": 0, "refused": {name: f"{exc.code}: {exc.message}" for name in wanted[symbol]}}
    while left:  # again for one another import changed meanwhile
        found = {}
        for symbol in left:
            try:
                found[symbol] = gather(market, month, cache, symbol, wanted[symbol], log)
            except Refusal as exc:
                refused(symbol, exc)
        reports.update({symbol: own.report for symbol, own in found.items()})
        try:
            left = write(market, month, found)
        except Refusal as exc:  # the klines are stored: their import does not fail with it
            for symbol in found:
                refused(symbol, exc)
            break
    return reports


def without(market: files.Market, month: date, changed: dict[str, dict[str, list[int]]]) -> list[files.Written]:
    """The month's file without the rows of the klines `changed` {contract: {interval: opens}}, restated since; none to
    write when it holds none of them."""
    rows = {}
    for symbol, stored in files.month_rows(market, "kline_flow", month, [symbol for symbol, own in changed.items() if own]).items():
        gone = [pc.and_(pc.equal(stored.column("interval"), interval), pc.is_in(stored.column("ts_open"), pa.array(opens)))
                for interval, opens in changed[symbol].items()]
        left = stored.filter(pc.invert(functools.reduce(pc.or_, gone)))
        if left.num_rows != stored.num_rows:
            rows[symbol] = left.combine_chunks()
    return [files.write_contracts(market, "kline_flow", month, rows)] if rows else []


def _gathered(held: list[pa.Table], month: date, cache: Path, symbol: str, intervals: list[str], log) -> tuple[dict, pa.Table]:
    """(Gathered.report, the rows) the sources give of what the stored klines and rows `held` lack."""
    stored, flow = held
    lacking = {}
    for interval in intervals:
        own, had = (table.filter(pc.equal(table.column("interval"), interval)) for table in (stored, flow))
        left = own.filter(pc.invert(pc.is_in(own.column("ts_open"), had.column("ts_open").combine_chunks())))
        if left.num_rows:
            lacking[interval] = left
    report: dict = {"rows": 0, "quote_outside": 0, "refused": {}}
    if len(lacking) > 1 and clock.day_ms(clock.next_month(month)) <= time.time() * 1000:
        # A closed month's archives side by side: one after another, two requests each, they take most of an import.
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda name: sources.monthly_archives(cache, "klines", symbol, name, [f"{month:%Y-%m}"]), lacking))
    found = [schema.KLINE_FLOW.schema.empty_table()]
    for interval, left in lacking.items():
        rows, outside, why = _given(cache, symbol, interval, month, left)
        if why is not None:
            report["refused"][interval] = why
            log(f"{symbol} {month:%Y-%m} {interval}: {why}")
        found.append(rows)
        report["rows"] += rows.num_rows
        report["quote_outside"] += outside
    return report, pa.concat_tables(found)


def rows_of(table: pa.Table, symbol: str, interval: str) -> pa.Table:
    """Source klines (SOURCE_SCHEMA) as kline_flow rows, exactly but for a binary float's tail (store.exact)."""
    columns = {"symbol": pa.array([symbol] * table.num_rows, pa.string()),
               "interval": pa.array([interval] * table.num_rows, pa.string()), "ts_open": table["open_time"]}
    for name in VALUES:
        scale = {"count": 0, "taker_buy_volume": series.VOLUME_SCALE}.get(name, series.PRICE_SCALE)
        label = f"{symbol} {interval} {name}"
        columns[name] = (store.exact if name.endswith("quote_volume") else store.scaled)(
            table[name], scale, label, float_tails=True)[0]
    return pa.table(columns, schema=schema.KLINE_FLOW.schema)


def _given(cache: Path, symbol: str, interval: str, month: date, left: pa.Table) -> tuple[pa.Table, int, str | None]:
    """(the kline_flow rows of the stored klines `left`, how many quote volumes lie outside their kline's volume at its
    low and high, why some have no row)."""
    step, name = schema.KLINE_INTERVALS[interval], f"{month:%Y-%m}"
    opens = left.column("ts_open").to_numpy()
    want = {column: left.column(column).to_numpy() for column in series.COLUMNS[1:]}
    waits, found, outside, unsound = np.ones(len(opens), bool), [schema.KLINE_FLOW.schema.empty_table()], 0, []

    def take(read) -> None:
        """Take the rows `read()` gives of the klines still without one; a row in no sound form costs only itself."""
        try:
            table = read()
        except (Refusal, pa.ArrowInvalid) as exc:
            return refused(exc)
        parts = [table.filter(pc.is_in(table["open_time"], pa.array(opens[waits])))]
        while parts:
            part = parts.pop()
            try:
                add(part)
            except (Refusal, pa.ArrowInvalid) as exc:
                refused(exc)
                if (half := part.num_rows // 2):
                    parts += [part.slice(half), part.slice(0, half)]

    def refused(exc: Exception) -> None:  # Arrow's: a value that is no number, or has more decimals than it holds
        if isinstance(exc, Refusal) and exc.code not in UNSOUND:
            raise exc
        unsound.append(str(exc))

    def add(table: pa.Table) -> None:
        nonlocal outside
        if not table.num_rows:
            return
        bars, _ = store.bar_rows(table, symbol, "LAST")
        at = np.searchsorted(opens, bars["ts_open"])
        rows = rows_of(table, symbol, interval)
        same = np.logical_and.reduce([bars[column] == want[column][at] for column in want])
        quote, taker = rows["quote_volume"], rows["taker_buy_quote_volume"]
        sound = pc.and_(pc.less_equal(rows["taker_buy_volume"], pa.array(bars["volume"])), pc.less_equal(taker, quote))
        same &= sound.to_numpy()
        value = quote.cast(pa.float64()).to_numpy() * 10.0 ** (series.PRICE_SCALE + series.VOLUME_SCALE)
        volume = bars["volume"].astype(float)  # the rounding of a float is far inside the margin
        kept = np.flatnonzero(same)  # each kline once: Binance has published a row twice
        same[np.setdiff1d(kept, kept[np.unique(at[kept], return_index=True)[1]])] = False
        outside += int(np.count_nonzero(same & ((value < volume * bars["low"] * (1 - 1e-6))
                                                | (value > volume * bars["high"] * (1 + 1e-6)))))
        found.append(rows.filter(pa.array(same)))
        waits[at[same]] = False

    for path in sources.monthly_archives(cache, "klines", symbol, interval, [name]).values():
        take(lambda path=path: series.archive_table(path, name, *series._bounds(name), step, SOURCE_SCHEMA))
    if waits.any():
        days = sorted({clock.ms_day(int(at)).isoformat() for at in opens[waits]})
        for day, path in sources.daily_archives(cache, "klines", symbol, days, interval).items():
            take(lambda path=path, day=day: series.archive_table(path, day, *series._bounds(day), step, SOURCE_SCHEMA))
    if waits.any():
        at = opens[waits]
        for run in np.split(at, np.nonzero(np.diff(at) != step)[0] + 1):
            try:
                rows = sources.rest_klines("LAST", symbol, interval, int(run[0]), int(run[-1]) + step)
            except Refusal as exc:
                if exc.code != "SOURCE_UNKNOWN_SYMBOL":
                    raise
                break  # a contract Binance dropped
            take(lambda rows=rows: series.rows_table(rows, SOURCE_SCHEMA))
    why, at = None, opens[waits].tolist()
    if at:
        why = f"no source gives the stored kline with sound taker buys at {len(at)} opens: {at[:5]}" + (
            f" ({unsound[-1][:200]})" if unsound else "")
    return pa.concat_tables(found), outside, why


def backfill(profile: dict, months: list[date], cache: Path, skipped: dict[tuple[str, str], list[date]], log, entry: dict,
             failed: Callable[[Exception], str], superseded: Callable[[], bool], spend=lambda: None) -> None:
    """The rows the stored klines of `months` lack (due), newest month first, for SECONDS: no other data of market.follow's
    round waits longer for a whole market's. A month's file is written once, with all that was gathered of it. An interval with a kline no source gives them for is `skipped` in that month
    until the service restarts, but in the newest month, whose later klines still come. `failed(failure)`: "retry" (a
    later round asks the contract again), "contract" (its intervals are skipped so) or else the backfill ends. It leaves
    the rest to a later round too once the round is `superseded`."""
    until, newest = time.monotonic() + SECONDS, max(months, default=None)
    market = files.open_market(profile, "import")
    entry.update(left=0, quote_outside=0)
    for month in sorted(months, reverse=True):
        found, asked, ended = {}, {}, False

        def refused(symbol: str, intervals: list[str], exc: Exception, month: date = month) -> None:
            nonlocal ended
            if (action := failed(exc)) == "retry":
                entry["left"] += 1
            elif action == "contract":
                log(f"{symbol} {month:%Y-%m}: no kline_flow: {exc}")
                passed(symbol, intervals)
            else:
                ended = True

        def passed(symbol: str, intervals: Iterable[str], month: date = month) -> None:
            for name in intervals if month != newest else ():
                skipped.setdefault(("kline_flow", f"{symbol} {name}"), []).append(month)
        for symbol, intervals in due(market, month).items():
            wanted = [name for name in intervals if month not in skipped.get(("kline_flow", f"{symbol} {name}"), ())]
            if not wanted:
                continue
            if time.monotonic() >= until or superseded():
                entry["left"] += 1
                continue
            asked[symbol] = wanted
            try:
                found[symbol] = gather(market, month, cache, symbol, wanted, log)
            except Exception as exc:
                refused(symbol, wanted, exc)
                if ended:
                    break
        try:
            moved = write(market, month, found)
        except Exception as exc:
            for symbol in found:
                left = entry["left"]
                refused(symbol, asked[symbol], exc)
                if month == newest and entry["left"] == left:  # skipped nowhere: asked again, and until then missing
                    entry["left"] += 1
            moved = list(found)
        else:
            entry["left"] += len(moved)
        for symbol, own in found.items():
            if symbol not in moved:
                entry["rows"] += own.report["rows"]
                entry["quote_outside"] += own.report["quote_outside"]
                passed(symbol, own.report["refused"])
        if ended:
            return
        if found:
            spend()
