"""Binance's own LAST klines of the intervals longer than a minute (`market.import_klines`), stored as Binance gives them
and as Paper and Live receive them (docs/plans/venue-klines-20261208.zh.md).

A contract's month is one row group of the month's file, holding every interval imported for it at the bar table's scales. A kline is imported once the market holds the contract's minutes through its close: the stored
one-minute LAST bars bound what is imported, so a kline's market day is its minutes'. Sources are stitched as the
minutes are (monthly archive, daily archive, public REST; market.stitch_series).

Each kline whose bucket holds every minute is checked against those minutes (market.derive_bars). One with a different
open, high, low or close is public REST's, which Paper's and Live's warm-up reads (#5095: on Binance incident days the
archives hold placeholders, and REST's kline is sometimes built from part of the trades its own minutes hold; the import
counts those); with no REST kline it is a source error that refuses the contract's month (SOURCE_CONFLICT). One with
those prices but over KLINE_VOLUME_SHORT less volume than the minutes is REST's when REST's has the same prices and the
minutes' volume (#6231; the owner, 2026-12-24). On incident days REST is often as short as the archive: such a kline is
stored as given, which is what Paper and Live read; the import counts it (`volume_short`), market coverage lists its day
and a replay names those it reads. A kline over missing minutes is stored unchecked and counted.

An import gathers what it adds before it takes the import lock, and writes the month's file once for all its contracts.
An import of a month the file already holds an interval of adds the klines after the stored ones, and the stored ones
must equal what the sources give again (MONTH_EXISTS otherwise).
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache, partial
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from engine.config import KLINE_VOLUME_SHORT
from market import files, history, importers, kline_flow, schema, series, store, universe
from market.sources import MINUTE
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse

INTERVALS = tuple(schema.KLINE_INTERVALS)
# The intervals a market keeps without being asked (the user's decision 2026-12-08: every Binance interval of 15 minutes
# and more); 3m and 5m are imported on demand, and kept current once held (market.follow).
PREPARED = ("15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d")
PRICES = ("open", "high", "low", "close")
# Nautilus's name of each interval's bar period: an exported kline is the bar type {id}-{period}-LAST-EXTERNAL.
PERIODS = {"3m": "3-MINUTE", "5m": "5-MINUTE", "15m": "15-MINUTE", "30m": "30-MINUTE", "1h": "1-HOUR", "2h": "2-HOUR",
           "4h": "4-HOUR", "6h": "6-HOUR", "8h": "8-HOUR", "12h": "12-HOUR", "1d": "1-DAY"}


def check_intervals(intervals) -> list[str]:
    if (not isinstance(intervals, (list, tuple)) or not intervals or len(set(intervals)) != len(intervals)
            or any(item not in schema.KLINE_INTERVALS for item in intervals)):
        raise refuse("USAGE_ERROR", f"--intervals {intervals!r}: each of {', '.join(INTERVALS)}, once",
                     missing=("--intervals",))
    return sorted(intervals, key=schema.KLINE_INTERVALS.__getitem__)


def held(market: files.Market, symbols: list[str] | None, month: date) -> dict[str, dict[str, int]]:
    """Per contract, each interval its file of `month` holds and the open of its latest kline there."""
    found: dict[str, dict[str, int]] = {}
    low, high = clock.day_ms(month), clock.day_ms(clock.next_month(month))
    for entry, batch in files.contract_batches(market, files.entries(market, "kline", symbols, low, high), ["interval", "ts_open"]):
        for interval, latest in zip(*_latest(batch), strict=True):
            own = found.setdefault(str(entry.symbol), {})
            own[interval] = max(own.get(interval, latest), latest)
    return found


def held_months(market: files.Market):
    """`held` of every contract by month, each month read once, when asked."""
    return cache(partial(held, market, None))


def _latest(batch: pa.RecordBatch) -> tuple[list[str], list[int]]:
    grouped = pa.table({"interval": batch.column("interval"), "ts_open": batch.column("ts_open")}).group_by(
        "interval").aggregate([("ts_open", "max")])
    return grouped.column("interval").to_pylist(), grouped.column("ts_open_max").to_pylist()


def bar_contracts(market: files.Market, month: date) -> dict[str, int]:
    """The contracts holding LAST minutes in `month`, each with the end of its last stored minute there."""
    low, high = clock.day_ms(month), clock.day_ms(clock.next_month(month))
    found: dict[str, int] = {}
    for entry in files.entries(market, "bar", None, low, high):
        for batch in files.file_batches(files.file_source(market, entry), schema.BAR,
                                        columns=["symbol", "price_type", "ts_open"]):
            last = pa.table(batch.filter(pc.equal(batch.column("price_type"), "LAST"))).group_by("symbol").aggregate(
                [("ts_open", "max")])
            for symbol, opened in zip(last.column("symbol").to_pylist(), last.column("ts_open_max").to_pylist(),
                                      strict=True):
                found[symbol] = max(found.get(symbol, 0), int(opened) + MINUTE)
    return dict(sorted(found.items()))


def wanted_intervals(held: dict[date, dict[str, dict[str, int]]]) -> list[str]:
    """The prepared intervals and every other one the market holds anywhere: an interval imported on demand is kept."""
    found = set(PREPARED) | {interval for months in held.values() for own in months.values() for interval in own}
    return check_intervals(sorted(found))


def due(held: dict[str, dict[str, int]], contracts: dict[str, int], intervals: list[str], low: int,
        end_ms: int, through: dict) -> dict[str, list[str]]:
    """{contract: intervals due} of one month starting at `low` whose bars end at `end_ms` (`contracts`: each one's
    end of its last stored minute): an interval whose next kline (its first, or the one after its latest) closes by
    the floor of that end to the interval, unless its klines were imported at this bars' end already (`through`). A
    contract whose minutes stop early (delisted) is not due again for klines its minutes never reach, after a restart
    too."""
    found = {}
    for symbol, after in contracts.items():
        if through.get(symbol) == end_ms:
            continue
        own = held.get(symbol, {})
        wanted = []
        for interval in intervals:
            step = schema.KLINE_INTERVALS[interval]
            if (own[interval] + step if interval in own else low) < after // step * step:
                wanted.append(interval)
        if wanted:
            found[symbol] = wanted
    return found


def unimported(market: files.Market, market_day: str, end_ms: int, intervals: Collection[str], symbols: Collection[str]) -> dict[str, list[date]]:
    """{interval of `intervals`: the months of bars before `end_ms` at the market day not imported yet}: no contract holds the
    interval's last kline that closes in the month's bars, or one of `symbols`, a member that month, holds no kline at all, left out
    by an import that stopped. Not told: a contract that holds others but lacks an interval others hold, or its latest
    klines. Its import was refused (15 of the 208,762 contract months and intervals of 2020 to 2026), left it out (`--symbols`) or
    stopped before it, which nothing stored tells apart."""
    found: dict[str, list[date]] = {}
    members: dict[date, set[str]] = {}
    for month, symbol in universe.months_of(market, market_day):
        members.setdefault(month, set()).add(symbol)

    def last(entry: files.DataFile, stop: int) -> dict[str, int]:
        return {interval: opened for interval in intervals if (
            opened := stop // (step := schema.KLINE_INTERVALS[interval]) * step - step) >= entry.start_ms}
    for entry in files.month_files(market, "bar", None, None, files.visible("bar", market_day, end_ms)):
        month, stop = clock.ms_day(entry.start_ms), min(entry.end_ms, end_ms, files.day_end("bar", market_day))
        held = files.entries(market, "kline", None, entry.start_ms, entry.end_ms)
        reached: dict[str, int] = {}
        absent = (members.get(month, set()) & set(symbols)) - {str(own.symbol) for own in held}
        ends = bar_contracts(market, month) if absent else {}
        if not any(last(entry, ends.get(symbol, 0)) for symbol in absent):  # one whose minutes reach no close has none to come
            for _, batch in files.contract_batches(market, held, ["interval", "ts_open"]):
                for interval, latest in zip(*_latest(batch), strict=True):
                    reached[interval] = max(latest, reached.get(interval, latest))
                if all(reached.get(interval, -1) >= opened for interval, opened in last(entry, stop).items()):
                    break
            else:  # the month's minutes may stop sooner than its days
                stop = min(stop, max(bar_contracts(market, month).values(), default=0))
        for interval, opened in last(entry, stop).items():
            if reached.get(interval, -1) < opened:
                found.setdefault(interval, []).append(month)
    return found


def import_month(profile: dict, month: date, cache: Path, intervals: list[str], symbols: list[str] | None = None,
                 log=print) -> dict:
    """market.import_klines: each contract's klines of `intervals` in `month` through its stored minutes, added to its
    month file (default: every contract holding LAST minutes that month; importers.import_contracts). A refused contract
    ends it once those gathered before it are written; its refusal names them. Then what Binance gives with them
    (market.kline_flow)."""
    wanted = check_intervals(intervals)

    def run(market: files.Market, scope: list[str] | None, start: int, end: int) -> dict:
        contracts = scope if scope is not None else bar_contracts(market, month)
        if not contracts:
            raise refuse("BARS_NOT_HELD", f"no contract holds LAST minutes in {month:%Y-%m}; import its bars first",
                         missing=(f"{month:%Y-%m}",))
        per_symbol: dict[str, dict] = {}
        left, stopped = list(contracts), None
        while left:  # again for one another import changed meanwhile
            found: dict[str, list[Gathered]] = {}
            for symbol in left:
                try:
                    found[symbol] = [gather(market, month, cache, symbol, wanted, log)]
                except Refusal as exc:
                    stopped = symbol, exc
                    break
            left = write(market, month, found)
            per_symbol.update({symbol: own.report for symbol, (own,) in found.items() if symbol not in left})
            found = {}  # not held while kline_flow gathers its own
            if stopped:
                break
        for symbol, flow in kline_flow.import_month(market, month, cache, dict.fromkeys(per_symbol, wanted), log).items():
            per_symbol[symbol]["flow"] = flow
        if stopped:
            importers.reraise_naming(stopped[1], stopped[0], [name for name, item in per_symbol.items() if item["rows"]])
        return {"intervals": wanted, "per_symbol": per_symbol}
    return importers.import_contracts(profile, month, symbols, importers.month_bounds, run, "the market holds no bars yet", locked=False)


@dataclass(frozen=True)
class Gathered:
    """One contract's klines of some intervals of a month, checked and not yet written (`gather`, `write`)."""
    rows: pa.Table  # all the month's of those intervals
    changed: dict[str, list[int]]  # {interval: opens} of stored klines restated
    report: dict
    basis: files.Basis


def gather(market: files.Market, month: date, cache: Path, symbol: str, intervals: list[str], log) -> Gathered:
    """`_gather`, and again with a new copy of the archives when it refuses what a cached one holds (importers.reread)."""
    def through(symbol: str) -> dict[str, date | None]:
        latest = held(market, [symbol], month).get(symbol, {})
        return {name: clock.ms_day(latest[name]) + timedelta(days=1) if name in latest else None for name in intervals}
    return importers.reread(cache, month, partial(_gather, market, month, cache, symbol, intervals, log), through, [symbol])


def write(market: files.Market, month: date, found: dict[str, list[Gathered]]) -> list[str]:
    """Write what was gathered of each contract (its intervals in one part or several) into the month's file, all at once
    under the import lock; the contracts left out, whose stored minutes or klines another import changed meanwhile."""
    found = {symbol: parts for symbol, parts in found.items() if any(part.report["rows"] or part.changed for part in parts)}
    if not found:
        return []
    with files.lock(market):
        moved = [symbol for symbol, parts in found.items() if not all(part.basis.stands() for part in parts)]
        rows = {symbol: partial(_merged, parts) for symbol, parts in found.items() if symbol not in moved}
        changed = {symbol: {interval: opens for part in found[symbol] for interval, opens in part.changed.items()} for symbol in rows}
        if rows:
            files.place(market, [*kline_flow.without(market, month, changed), files.write_contracts(market, "kline", month, rows)])
    return moved


def _merged(parts: list[Gathered], stored: pa.Table) -> pa.Table:
    """A contract's `stored` rows with those of the gathered intervals in place of its own."""
    new = pa.concat_tables([part.rows for part in parts])
    kept = stored.filter(pc.invert(pc.is_in(stored.column("interval"), pc.unique(new.column("interval")))))
    return pa.concat_tables([kept, new]).sort_by([(name, "ascending") for name in schema.KLINE.key]).combine_chunks()


def _gather(market: files.Market, month: date, cache: Path, symbol: str, intervals: list[str], log) -> Gathered:
    """One contract's klines of `intervals` in `month`, checked against its stored minutes."""
    label = f"{symbol} {month:%Y-%m}"
    low, high = clock.day_ms(month), clock.day_ms(clock.next_month(month))
    basis = files.Basis(market)
    minutes = basis.read("bar", month, lambda: history.read_bars(market, None, symbol, "LAST", low, high))
    if not len(minutes["ts_open"]):
        raise refuse("BARS_NOT_HELD", f"{label}: the market holds no LAST minutes of it; import its bars first",
                     missing=(symbol,))
    stored = basis.read("kline", month, lambda: files.month_rows(market, "kline", month, [symbol])[symbol])
    kept: list[pa.Table] = []
    report: dict = {"rows": 0, "intervals": {}}
    restated, changed = 0, {}
    after = int(minutes["ts_open"][-1]) + MINUTE  # the end of the last stored minute
    for interval in intervals:
        step = schema.KLINE_INTERVALS[interval]
        end = after // step * step
        own = stored.filter(pc.equal(stored.column("interval"), interval))
        # Resumed: the stored minutes show it traded this month, so a window no archive holds yet is REST's (#5121).
        table, _, used = series.stitch_series(cache, symbol, "LAST", low, end, True, False, interval, with_source=True)
        taken = dict(zip(table["open_time"].to_pylist(), table["source"].to_pylist(), strict=True)) \
            if table.num_rows else {}
        bars, _ = store.bar_rows(table, symbol, "LAST") if table.num_rows else (store._empty_bars(), 0)

        def rest(a: int, b: int, interval: str = interval) -> dict[str, np.ndarray]:
            answered = series._rest("LAST", symbol, a, b, False, interval)
            return store.bar_rows(answered, symbol, "LAST")[0] if answered.num_rows else store._empty_bars()
        archived = {name: values.copy() for name, values in bars.items()}
        reading = check(label, interval, bars, minutes, step, rest, own)
        used = dict(used)
        settled = reading.pop("settled")
        for opened in settled:  # REST's now, no longer the archive's (#5126)
            used[series.SOURCES[taken[opened]]] -= 1
            used["rest"] += 1
        if replaced := _same_as_stored(label, interval, own, bars, archived, set(settled)):
            restated, changed[interval] = restated + replaced, settled
        new = int(np.count_nonzero(bars["ts_open"] > (pc.max(own.column("ts_open")).as_py() if own.num_rows else -1)))
        kept.append(_rows(symbol, interval, bars))
        report["intervals"][interval] = {"rows": new, **reading, "source_rows": used}
        report["rows"] += new
    rows = files.contract_rows("kline", month, symbol, pa.concat_tables(kept).sort_by(
        [(name, "ascending") for name in schema.KLINE.key]).combine_chunks().to_batches())
    unlike = sum(reading["unlike_minutes"] for reading in report["intervals"].values())
    whole = sum(reading["volume_replaced"] for reading in report["intervals"].values())
    short = sum(reading["volume_short"] for reading in report["intervals"].values())
    log(f"{label}: {report['rows']} klines of {', '.join(intervals)}"
        + (f", {unlike} of them public REST's unlike the minutes" if unlike else "")
        + (f", {whole} of them public REST's for its volume" if whole else "")
        + (f", {short} short of their minutes' volume" if short else "")
        + (f", {restated} stored ones restated" if restated else ""))
    return Gathered(rows, changed, report, basis)


def _same_as_stored(label: str, interval: str, own: pa.Table, bars: dict[str, np.ndarray],
                    archived: dict[str, np.ndarray], settled: set[int]) -> int:
    """The stored klines of `interval` are what the sources give again (MONTH_EXISTS otherwise), but for one stored as
    the archive gives it that public REST settles now (`settled`): the minutes under it were restated (#5122), and REST's
    replaces it, or one short of volume that REST gives whole (#6231). Nothing is added before the last stored one (#5520), as for the minutes (store._compare_bars). The
    count of those restated."""
    index = {int(ts): i for i, ts in enumerate(bars["ts_open"])}
    held = set(own.column("ts_open").to_pylist())
    last = max(held, default=-1)
    added = sorted(ts for ts in index if ts < last and ts not in held)
    if added:
        raise refuse("MONTH_EXISTS", f"{label} {interval}: the sources now hold klines inside the stored ones at "
                                     f"{added[:5]}", missing=(label, *map(str, added[:5])))
    restated = 0
    for row in own.to_pylist():
        i = index.get(row["ts_open"])
        if i is not None and row["ts_open"] in settled and all(
                int(archived[name][i]) == row[name] for name in series.COLUMNS[1:]):
            restated += 1
        elif i is None or any(int(bars[name][i]) != row[name] for name in series.COLUMNS[1:]):
            raise refuse("MONTH_EXISTS", f"{label} {interval}: the sources now differ from the stored kline at "
                                         f"{row['ts_open']}", missing=(label, str(row["ts_open"])))
    return restated


def check(label: str, interval: str, klines: dict[str, np.ndarray], minutes: dict[str, np.ndarray],
          step: int, rest=None, stored: pa.Table | None = None) -> dict:
    """Readings of the klines against the stored minutes; SOURCE_CONFLICT when a kline whose bucket holds every minute
    has another open, high, low or close than those minutes give (market.derive_bars). `volume_short`
    counts those that end holding less volume than their minutes (compare), stored as Binance gives them.

    `rest(start_ms, end_ms)`: public REST's klines of the interval. An archive kline that differs is replaced in
    `klines` by REST's, SOURCE_CONFLICT only when REST holds none (#5095: on Binance incident days the archives of
    longer intervals hold the placeholders the minute archives held; REST gives what Paper's and Live's warm-up
    reads). `settled` lists their opens, `unlike_minutes` counts those of them whose REST kline still differs from the
    minutes: on some of those days Binance's REST kline is built from part of the trades its own minutes hold.
    `checked` counts the klines over every minute that end equal in price to them (#5126).

    One short of volume alone is replaced likewise by REST's when that has the same prices and a volume within
    KLINE_VOLUME_SHORT of the minutes' (`volume_replaced`), or, where REST holds none any more, by such a one already
    `stored`, REST's of an earlier import."""
    derived, index, (checked, unchecked, without, differs, short) = compare(klines, minutes, step)
    settled, unlike, replaced = [], 0, 0
    if (differs or short) and rest is not None:
        runs: list[list[int]] = []
        for opened in sorted({*differs, *short}):
            if runs and runs[-1][1] == opened:
                runs[-1][1] = opened + step
            else:
                runs.append([opened, opened + step])
        wanted, answered = {*differs, *short}, {}
        for a, b in runs:
            found = rest(a, b)
            answered.update({int(ts): {name: int(found[name][k]) for name in series.COLUMNS}
                             for k, ts in enumerate(found["ts_open"].tolist()) if int(ts) in wanted})
        rows = {int(ts): k for k, ts in enumerate(klines["ts_open"].tolist())}
        kept = {row["ts_open"]: row for row in stored.filter(pc.is_in(stored.column("ts_open"), pa.array(
            sorted(short), pa.int64()))).to_pylist()} if stored is not None else {}
        prices = set(differs)
        for ts in sorted(wanted):
            row = answered.get(ts) or (kept.get(ts) if ts not in prices else None)
            whole = {name: int(derived[name][index[ts]]) for name in (*PRICES, "volume")}
            if row is None or ts not in prices and (any(row[name] != whole[name] for name in PRICES) or abs(
                    row["volume"] - whole["volume"]) > whole["volume"] * KLINE_VOLUME_SHORT):
                continue
            for name in series.COLUMNS:
                klines[name][rows[ts]] = row[name]
            if ts in answered:
                settled.append(ts)
            unlike += any(row[name] != whole[name] for name in PRICES)
            replaced += ts not in prices
        differs = [ts for ts in differs if ts not in answered]
        short = compare(klines, minutes, step)[2][4]
    if differs:
        raise refuse("SOURCE_CONFLICT", f"{label} {interval}: Binance's klines differ in price from the stored minutes at "
                                        f"open_time {differs[:5]}", missing=(label, *map(str, differs[:5])))
    held_klines = set(klines["ts_open"].tolist())
    missing = sum(1 for ts in derived["ts_open"].tolist() if ts not in held_klines
                  and ts + step <= int(minutes["ts_open"][-1]) + MINUTE)
    return {"checked": checked - unlike, "unchecked": unchecked, "without_minutes": without, "missing": missing,
            "settled": settled, "unlike_minutes": unlike, "volume_replaced": replaced, "volume_short": len(short)}


def compare(klines: dict[str, np.ndarray], minutes: dict[str, np.ndarray], step: int
            ) -> tuple[dict[str, np.ndarray], dict[int, int], tuple[int, int, int, list[int], dict[int, float]]]:
    """The klines of one interval against the minutes (market.derive_bars): the derived bars, the row of each derived
    open, and (checked: klines over every minute, unchecked: over missing minutes, without minutes, the opens of the
    checked ones whose open, high, low or close differs from those minutes, and {open: share} of the checked ones holding
    over KLINE_VOLUME_SHORT less volume than those minutes, with the share of it they hold)."""
    derived = series.derive_bars(minutes, step)
    opens = series.buckets(np.asarray(minutes["ts_open"], np.int64), step)
    counts = dict(zip(*np.unique(opens, return_counts=True), strict=True))
    whole = step // MINUTE
    index = {int(ts): i for i, ts in enumerate(derived["ts_open"])}
    checked, unchecked, without, differs, short = 0, 0, 0, [], {}
    for k, ts in enumerate(klines["ts_open"].tolist()):
        i = index.get(ts)
        if i is None:
            without += 1
            continue
        if counts[ts] != whole:
            unchecked += 1
            continue
        checked += 1
        if any(int(klines[name][k]) != int(derived[name][i]) for name in PRICES):
            differs.append(ts)
        if (volume := int(klines["volume"][k])) < (whole_volume := int(derived["volume"][i])) * (1 - KLINE_VOLUME_SHORT):
            short[ts] = volume / whole_volume
    return derived, index, (checked, unchecked, without, differs, short)


def _rows(symbol: str, interval: str, bars: dict[str, np.ndarray]) -> pa.Table:
    count = len(bars["ts_open"])
    return pa.table([pa.array([symbol] * count, pa.string()), pa.array([interval] * count, pa.string()),
                     *(pa.array(bars[name], pa.int64()) for name in series.COLUMNS)], schema=schema.KLINE.schema)


def stored(market: files.Market, market_day: str, symbol: str, end_ms: int, start_ms: int | None = None) -> dict[str, dict[str, np.ndarray]]:
    """market.stored_klines: per interval the market holds of `symbol` at the market day, its klines that close at or
    before `end_ms`, in open order (the export's history and window bars); `start_ms`: none opens before it."""
    found: dict[str, list[pa.RecordBatch]] = {}
    for batch in files.read_table(market, market_day, "kline", [symbol], start_ms, end_ms):
        for interval in pc.unique(batch.column("interval")).to_pylist():
            found.setdefault(interval, []).append(batch.filter(pc.equal(batch.column("interval"), interval)))
    result = {}
    for interval in sorted(found, key=schema.KLINE_INTERVALS.__getitem__):
        table = pa.Table.from_batches(found[interval]).sort_by("ts_open")
        bars = {name: table.column(name).to_numpy() for name in series.COLUMNS}
        result[interval] = {name: values[bars["ts_open"] + schema.KLINE_INTERVALS[interval] <= end_ms]
                            for name, values in bars.items()}
    return result


def inside(held: dict[str, dict[str, np.ndarray]], low: int, high: int | None) -> dict[str, dict[str, np.ndarray]]:
    """Of each interval's klines (stored), those that open at or after `low` and close by `high` (None: no bound)."""
    found = {}
    for interval, bars in held.items():
        opens, step = bars["ts_open"], schema.KLINE_INTERVALS[interval]
        keep = (opens >= low) & (True if high is None else opens + step <= high)
        found[interval] = {name: values[keep] for name, values in bars.items()}
    return found
