"""Kline series (`market.stitch_series`, `market.missing_intervals`, `market.derive_bars`) and the months no source
holds (`market.no_source`).

Sources are stitched in one order (monthly archive, daily archive, public REST) and the stitch is
invisible above this module: a series is one sorted, duplicate-free run of closed klines of one interval, and a
kline two sources both hold must agree field by field, except that a minute the monthly and daily archives hold
differently is public REST's when REST equals one of them (#5091). Klines no source holds stay missing and
are returned as half-open intervals. `derive_bars` aggregates minutes by one rule, to check Binance's own klines of a
longer interval against the stored minutes (market.klines).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
import io
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

from market import sources
from market.sources import DAY, MINUTE
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


COLUMNS = ("ts_open", "open", "high", "low", "close", "volume")
KLINE_SCHEMA = pa.schema([("open_time", pa.int64()), *((name, pa.string()) for name in sources.COLUMNS[1:6]),
                          ("close_time", pa.int64())])
PRICE_SCALE, VOLUME_SCALE = 8, 4  # the stored integer scales; sources agree at these
_QUANTA = {name: Decimal(1).scaleb(-(VOLUME_SCALE if name == "volume" else PRICE_SCALE))
           for name in ("open", "high", "low", "close", "volume")}


def _same_row(a: dict, b: dict) -> bool:
    """Two sources' rows of one minute agree: equal times and every value equal at the stored scale (an
    archive's 1.50 and REST's 1.5 are one value; a binary-float volume tail rounds as the import does)."""
    if (a["open_time"], a["close_time"]) != (b["open_time"], b["close_time"]):
        return False
    try:
        return all(Decimal(a[name]).quantize(quantum, ROUND_HALF_EVEN) == Decimal(b[name]).quantize(quantum,
                                                                                                    ROUND_HALF_EVEN)
                   for name, quantum in _QUANTA.items())
    except (InvalidOperation, TypeError):
        return a == b
PRICE_TYPES = ("LAST", "MARK")


def _bounds(period: str) -> tuple[int, int]:
    """[start, end) UTC milliseconds of an archive period, 'YYYY-MM' or 'YYYY-MM-DD'."""
    day = date.fromisoformat(period + "-01" if len(period) == 7 else period)
    return clock.day_ms(day), clock.day_ms(clock.next_month(day) if len(period) == 7 else day + timedelta(days=1))


def _days(start_ms: int, end_ms: int, month: str | None = None) -> list[str]:
    found, day = [], clock.ms_day(start_ms)
    while clock.day_ms(day) < end_ms:
        if month is None or day.strftime("%Y-%m") == month:
            found.append(day.isoformat())
        day += timedelta(days=1)
    return found


# market.missing_intervals

def missing_intervals(times, start_ms: int, end_ms: int, step_ms: int = MINUTE, volume=None) -> dict:
    """market.missing_intervals: the missing [from, to) runs of the step grid in [start_ms, end_ms) and the
    held and zero-volume counts; facts only, nothing filled."""
    times = np.asarray(times, dtype=np.int64)
    if len(times) and (np.any(np.diff(times) <= 0) or np.any((times - start_ms) % step_ms)):
        raise refuse("GRID_MISALIGNED", "times are not strictly increasing on the step grid")
    if volume is not None and len(np.asarray(volume)) != len(times):
        raise refuse("GRID_MISALIGNED", "volume and times differ in length")
    if start_ms >= end_ms:
        return {"intervals": [], "missing_count": 0, "present_count": 0, "first_ms": None, "last_ms": None,
                "zero_volume_count": None if volume is None else 0}
    inside = (times >= start_ms) & (times < end_ms)
    held = times[inside]
    edges = np.concatenate([[start_ms - step_ms], held, [end_ms]])
    jumps = np.nonzero(np.diff(edges) > step_ms)[0]
    intervals = [(int(edges[i] + step_ms), int(edges[i + 1])) for i in jumps]
    return {"intervals": intervals, "missing_count": int(sum((b - a) // step_ms for a, b in intervals)),
            "present_count": int(len(held)), "first_ms": int(held[0]) if len(held) else None,
            "last_ms": int(held[-1]) if len(held) else None,
            "zero_volume_count": None if volume is None else int(np.count_nonzero(np.asarray(volume)[inside] == 0))}


# market.stitch_series

SOURCES = ("monthly", "daily", "rest")


def _tagged(table: pa.Table, source: int) -> pa.Table:
    return table.append_column("source", pa.array(np.full(table.num_rows, source, np.int8)))


def _held_twice(parts: list[pa.Table], start_ms: int, end_ms: int) -> tuple[pa.Table, np.ndarray, dict]:
    """The parts as one table in [start_ms, end_ms) sorted by time and source, the row indices whose next row holds the
    same kline, and {open_time: (row, row)} of those that differ."""
    parts = [part for part in parts if part.num_rows]
    table = pa.concat_tables(parts) if parts else _tagged(KLINE_SCHEMA.empty_table(), 0)
    table = table.filter(pc.and_(pc.greater_equal(table["open_time"], start_ms), pc.less(table["open_time"], end_ms)))
    table = table.sort_by([("open_time", "ascending"), ("source", "ascending")])
    times = table["open_time"].to_numpy()
    same = np.nonzero(np.diff(times) == 0)[0]
    if not len(same):
        return table, same, {}
    fields = table.drop_columns(["source"])
    first, second = fields.take(pa.array(same)), fields.take(pa.array(same + 1))
    # Equal text is an equal value; only rows whose text differs are compared at the stored scale.
    unequal = np.zeros(len(same), bool)
    for name in fields.column_names:
        unequal |= ~pc.fill_null(pc.equal(first[name], second[name]), False).to_numpy(zero_copy_only=False)
    rows = np.nonzero(unequal)[0]
    if not len(rows):
        return table, same, {}
    first, second = first.take(pa.array(rows)).to_pylist(), second.take(pa.array(rows)).to_pylist()
    return table, same, {int(times[same[i]]): (a, b) for i, a, b in zip(rows, first, second, strict=True)
                         if not _same_row(a, b)}


def _merge(parts: list[pa.Table], start_ms: int, end_ms: int, label: str, step: int = MINUTE) -> pa.Table:
    """One sorted run without duplicates in [start_ms, end_ms); a kline held twice must agree on every field.
    Parts carry a `source` column; of equal duplicates the earlier source is kept."""
    table, differ = _once(parts, start_ms, end_ms)
    if differ:
        differs = sorted(differ)
        raise refuse("SOURCE_CONFLICT", f"{label}: sources disagree at open_time {differs[:5]}",
                     missing=tuple(str(item) for item in differs[:5]))
    if table.num_rows:
        opens = table["open_time"].to_numpy()
        bad = (table["close_time"].to_numpy() != opens + step - 1) | (opens % step != 0)
        if bad.any():
            at = int(opens[int(np.argmax(bad))])
            raise refuse("SOURCE_SHAPE", f"{label}: the row at {at} is not a closed kline of its interval",
                         missing=(str(at),))
    return table


def _rest(price_type: str, symbol: str, start_ms: int, end_ms: int, trading: bool, interval: str = "1m") -> pa.Table:
    """Public REST klines; a contract no longer trading may be unknown to REST, which then has none."""
    try:
        return rows_table(sources.rest_klines(price_type, symbol, interval, start_ms, end_ms))
    except Refusal as exc:
        if exc.code == "SOURCE_UNKNOWN_SYMBOL" and not trading:
            return KLINE_SCHEMA.empty_table()
        raise


def _once(parts: list[pa.Table], start_ms: int, end_ms: int) -> tuple[pa.Table, dict]:
    """The parts as one sorted table, a kline held twice kept once (the earlier source's), and the klines held
    differently (`_held_twice`)."""
    table, same, differ = _held_twice(parts, start_ms, end_ms)
    keep = np.ones(table.num_rows, bool)
    keep[same + 1] = False
    return table.filter(pa.array(keep)), differ


def _flat(table: pa.Table) -> np.ndarray:
    """Rows that are flat (high equal to low) with zero volume: what Binance's archives hold for a minute without
    trades, and on some incident days for minutes with trades (#5096)."""
    if not table.num_rows:
        return np.zeros(0, bool)
    return (pc.equal(pc.cast(table["volume"], pa.float64()), 0.0).to_numpy(zero_copy_only=False)
            & pc.equal(pc.cast(table["high"], pa.float64()), pc.cast(table["low"], pa.float64()))
            .to_numpy(zero_copy_only=False))


def _settled(parts: list[pa.Table], start_ms: int, end_ms: int, label: str, step: int, rest,
             placeholders: np.ndarray | None = None) -> list[pa.Table]:
    """The archive parts with the klines public REST settles replaced by its row, which Paper and Live receive: one
    the monthly and daily archives hold differently (#5091: either one can be wrong), where REST must equal one of
    the two (SOURCE_CONFLICT when it holds neither), a flat zero-volume one at a placeholder minute (#5096,
    `placeholder_minutes`) and any one at the minute before or after a run of them, which the archives hold with part
    of its trades (#5095); a kline REST holds none of keeps the archive row."""
    table, differ = _once(parts, start_ms, end_ms)
    opens = table["open_time"].to_numpy()
    held = placeholders if placeholders is not None else np.empty(0, np.int64)
    edges = np.setdiff1d(np.concatenate([held - MINUTE, held + MINUTE]), held)
    flat = opens[(_flat(table) & np.isin(opens, held)) | np.isin(opens, edges)].tolist()
    wanted = {*differ, *flat}
    at = sorted(wanted)
    if not at:
        return parts
    runs: list[list[int]] = []
    for opened in at:
        if runs and runs[-1][1] == opened:
            runs[-1][1] = opened + step
        else:
            runs.append([opened, opened + step])
    answered = {row["open_time"]: row for a, b in runs for row in rest(a, b).to_pylist() if row["open_time"] in wanted}
    unsettled = [opened for opened in sorted(differ) if opened not in answered
                 or not any(_same_row(answered[opened], row) for row in differ[opened])]
    if unsettled:
        raise refuse("SOURCE_CONFLICT", f"{label}: the monthly and daily archives disagree and REST holds neither at "
                     f"open_time {unsettled[:5]}", missing=tuple(str(item) for item in unsettled[:5]))
    if not answered:
        return parts
    drop = pa.array(sorted(answered), pa.int64())
    kept = [part.filter(pc.invert(pc.is_in(part["open_time"], value_set=drop))) for part in parts]
    return [*kept, _tagged(rows_table([tuple(answered[opened].values()) for opened in sorted(answered)]), 2)]


def flat_minutes(archive_cache: Path, symbol: str, start_ms: int, end_ms: int) -> dict:
    """market.flat_minutes: of one contract's LAST minutes in [start_ms, end_ms) and the minute on each side (a run of
    placeholders there makes the window's first or last minute its neighbour; read from the daily archives) as its
    monthly and daily archives hold them (no REST asked), the first and last held minute, the count held, the flat
    zero-volume minutes, and the count held before each UTC midnight in the window (`before_day`, for
    `placeholders_through`)."""
    kind = sources.KIND_OF["LAST"]
    low, high = start_ms - MINUTE, end_ms + MINUTE
    parts = [_tagged(archive_table(path, period, *_bounds(period)), 0) for period, path in sources.monthly_archives(
        archive_cache, kind, symbol, "1m", clock.month_names(start_ms, end_ms)).items()]
    parts += [_tagged(archive_table(path, day, *_bounds(day)), 1)
              for day, path in sources.daily_archives(archive_cache, kind, symbol, _days(low, high)).items()]
    table, _ = _once(parts, low, high)
    opens = table["open_time"].to_numpy()
    midnights = np.arange(start_ms - start_ms % DAY + DAY, end_ms + 1, DAY)
    return {"symbol": symbol, "first": int(opens[0]) if len(opens) else None,
            "last": int(opens[-1]) if len(opens) else None, "held": len(opens), "flat": opens[_flat(table)],
            "before_day": dict(zip(midnights.tolist(), np.searchsorted(opens, midnights).tolist(), strict=True))}


PLACEHOLDER_SHARE = 0.2  # incident minutes measured 100% of the liquid contracts flat, ordinary months at most 8%
LIQUID_SHARE = 0.01  # a contract flat in fewer than 1% of its held minutes trades every minute in ordinary times
MIN_LIQUID = 10  # fewer liquid contracts holding a minute are no cross-section: an outage is not told from a pause
# The cross-section every bar import reads, whichever contracts it takes (#5131): the USDT perpetuals Binance listed
# first, from 2019-09 to 2020-02, archived since. On the months measured on 2026-12-22 it found the placeholder
# minutes every eligible contract found (#5874), and costs a narrowed import those contracts' downloads only.
REFERENCE = frozenset({
    "ADAUSDT", "ATOMUSDT", "BATUSDT", "BCHUSDT", "BNBUSDT", "BTCUSDT", "DASHUSDT", "EOSUSDT", "ETCUSDT", "ETHUSDT",
    "IOSTUSDT", "IOTAUSDT", "LINKUSDT", "LTCUSDT", "NEOUSDT", "ONTUSDT", "QTUMUSDT", "TRXUSDT", "VETUSDT", "XLMUSDT",
    "XMRUSDT", "XRPUSDT", "XTZUSDT", "ZECUSDT"})


def placeholder_minutes(found: list[dict]) -> np.ndarray:
    """market.placeholder_minutes: the minutes at which at least PLACEHOLDER_SHARE of the liquid contracts holding
    them (`flat_minutes` of each, flat in fewer than LIQUID_SHARE of their minutes, at least MIN_LIQUID of them, #5131)
    are flat with zero volume: an exchange incident's placeholders, not a market without trades (#5096)."""
    liquid = [item for item in found if item["held"] and len(item["flat"]) < LIQUID_SHARE * item["held"]]
    if not liquid:
        return np.empty(0, np.int64)
    times, counts = np.unique(np.concatenate([item["flat"] for item in liquid]), return_counts=True)
    firsts, lasts = np.sort([item["first"] for item in liquid]), np.sort([item["last"] for item in liquid])
    holding = np.searchsorted(firsts, times, "right") - np.searchsorted(lasts, times, "left")
    return times[(counts >= PLACEHOLDER_SHARE * holding) & (holding >= MIN_LIQUID)]


def placeholders_through(found: list[dict], end_ms: int) -> np.ndarray:
    """The placeholder minutes an import of the window ending at the midnight `end_ms` found (`placeholder_minutes` of
    the `flat_minutes` cut there): an open month's earlier imports, which its extension keeps as they settled them."""
    cut = []
    for item in found:
        held = item["before_day"].get(end_ms, 0)
        if held:
            opened = item["flat"] < end_ms
            cut.append({**item, "held": held, "last": min(item["last"], end_ms - MINUTE), "flat": item["flat"][opened]})
    return placeholder_minutes(cut)


def stitch_series(archive_cache: Path, symbol: str, price_type: str, start_ms: int, end_ms: int, resumed: bool,
                  trading: bool, interval: str = "1m", placeholders: np.ndarray | None = None,
                  with_source: bool = False) -> tuple[pa.Table, list[tuple[int, int]], dict]:
    """market.stitch_series: (kline table, gap intervals, rows taken per source) of one series of `interval` in
    [start_ms, end_ms).

    `resumed`: start_ms continues stored minutes, so gaps count from it; otherwise from the first minute
    any source holds. `trading`: the contract still trades, so minutes up to end_ms are expected;
    otherwise up to the last minute any source holds. The edges outside the held minutes are asked of
    every source too: a listing or delisting month answers nothing there and reports no gap. `placeholders`: the
    month's placeholder minutes (`placeholder_minutes`); a flat zero-volume minute there is public REST's.
    `with_source`: the table keeps each row's source, its index in SOURCES.
    """
    if price_type not in PRICE_TYPES:
        raise refuse("PRICE_TYPE_UNKNOWN", f"price type {price_type!r} is neither LAST nor MARK",
                     missing=(str(price_type),))
    sources.check_symbol(symbol)
    label = f"{symbol} {price_type}" + ("" if interval == "1m" else f" {interval}")
    empty = KLINE_SCHEMA.empty_table()
    if start_ms >= end_ms:
        return empty, [], {name: 0 for name in SOURCES}
    if interval not in sources.STEP_MS:
        raise refuse("SOURCE_SHAPE", f"{label}: {interval!r} is no Binance kline interval", missing=(str(interval),))
    step = sources.STEP_MS[interval]
    if start_ms % step or end_ms % step:
        raise refuse("SOURCE_SHAPE", f"{label}: [{start_ms}, {end_ms}) is not on the {interval} grid")
    kind = sources.KIND_OF[price_type]
    months = clock.month_names(start_ms, end_ms)
    monthly = sources.monthly_archives(archive_cache, kind, symbol, interval, months)
    parts = [_tagged(archive_table(path, period, *_bounds(period), step), 0) for period, path in monthly.items()]
    fetched: set[str] = set()

    def add_days(days: list[str]) -> None:
        wanted = [day for day in days if day not in fetched]
        fetched.update(wanted)
        if wanted:
            found = sources.daily_archives(archive_cache, kind, symbol, wanted, interval)
            parts.extend(_tagged(archive_table(path, day, *_bounds(day), step), 1) for day, path in found.items())

    if interval == "1m":
        # Both minute archives, every day: on some days one of them is wrong, and REST settles which (#5091).
        add_days(_days(start_ms, end_ms))
        parts[:] = _settled(parts, start_ms, end_ms, label, step,
                            lambda a, b: _rest(price_type, symbol, a, b, trading, interval), placeholders)
    else:
        add_days([day for month in months if month not in monthly for day in _days(start_ms, end_ms, month)])
    table = _merge(parts, start_ms, end_ms, label, step)
    if not table.num_rows and (trading or resumed):
        # No archive at all (Binance publishes no markPriceKlines for some contracts, e.g. non-ASCII
        # ones, and none yet for a contract listed this month): public REST for the whole window.
        parts.append(_tagged(_rest(price_type, symbol, start_ms, end_ms, trading, interval), 2))
        table = _merge(parts, start_ms, end_ms, label, step)

    def gaps_of(found: pa.Table) -> list[tuple[int, int]]:
        if not found.num_rows:
            return [(start_ms, end_ms)] if resumed and trading else []
        times = found["open_time"].to_numpy()
        low = start_ms if resumed else int(times[0])
        high = end_ms if trading else int(times[-1]) + step
        return missing_intervals(times, low, high, step)["intervals"] if low < high else []

    def wanted_of(found: pa.Table) -> list[tuple[int, int]]:
        """The gaps and the edges outside the held minutes that no gap counts: both asked of every source."""
        wanted = gaps_of(found)
        if found.num_rows:
            first, after = int(found["open_time"][0].as_py()), int(found["open_time"][-1].as_py()) + step
            wanted += [(start_ms, first)] if not resumed and start_ms < first else []
            wanted += [(after, end_ms)] if not trading and after < end_ms else []
        return wanted

    wanted = wanted_of(table)
    if wanted:
        add_days(sorted({day for a, b in wanted for day in _days(a - a % DAY, b)}))
        table = _merge(parts, start_ms, end_ms, label, step)
        wanted = wanted_of(table)
    for a, b in wanted:
        found = _rest(price_type, symbol, a, b, trading, interval)
        if found.num_rows:
            parts.append(_tagged(found, 2))
    if wanted:
        table = _merge(parts, start_ms, end_ms, label, step)
    gaps = gaps_of(table)
    counts = np.bincount(table["source"].to_numpy(), minlength=3) if table.num_rows else np.zeros(3, np.int64)
    return (table if with_source else table.drop_columns(["source"])), gaps, {
        name: int(counts[i]) for i, name in enumerate(SOURCES)}


def no_source(cache: Path, symbol: str, start_ms: int, end_ms: int, onboard: int | None, trading: bool) -> bool:
    """No source holds the contract's month [start_ms, end_ms), which no stored minute continues: Binance published
    none of its monthly kline, mark-price and funding archives (mark prices may go on after the last trade), and
    the contract did not trade then: the month ended before its onboard time, or the contract no longer trades and
    the month after next has begun (a month's archives come out early in the next one). A relisted contract's months
    before its latest onboard time keep their archives, so they are no such month."""
    month = clock.ms_day(start_ms).replace(day=1)
    settled = clock.next_month(clock.next_month(month)) <= datetime.now(UTC).date()
    if not (onboard is not None and end_ms <= onboard or not trading and settled):
        return False
    months = clock.month_names(start_ms, end_ms)
    return not any(sources.monthly_archives(cache, kind, symbol, interval, months) for kind, interval in (
        (sources.KIND_OF["LAST"], "1m"), (sources.KIND_OF["MARK"], "1m"), ("fundingRate", None)))


def day_awaited(cache: Path, day_ms: int, end_ms: int) -> bool:
    """Whether the daily archive of the UTC day at `day_ms`, the first without a minute of a contract that is not
    `TRADING`, may still come out: the day closed less than a day ago, or less than three and no reference contract has
    its own yet. A day from `end_ms` on is not imported. Stored without its minutes, the day would refuse them in every
    later import."""
    day = clock.ms_day(day_ms)
    age = (datetime.now(UTC).date() - day).days
    return day_ms < end_ms and (age <= 1 or age <= 3 and not any(
        sources.daily_archives(cache, sources.KIND_OF["LAST"], symbol, [day.isoformat()]) for symbol in sorted(REFERENCE)))


# market.derive_bars

def _check_minutes(bars: dict, code: str) -> None:
    ts = np.asarray(bars["ts_open"], dtype=np.int64)
    if len(ts) and (np.any(np.diff(ts) <= 0) or np.any(ts % MINUTE)):
        raise refuse(code, "bar open times are not strictly increasing whole minutes")


def buckets(ts: np.ndarray, step: int = DAY) -> np.ndarray:
    return ts // step * step


def derive_bars(minute_bars: dict[str, np.ndarray], step: int = DAY) -> dict[str, np.ndarray]:
    """market.derive_bars: one-minute integer bars aggregated into UTC buckets of `step` (a day by default). Open is the
    first traded minute's open; high and low are over traded minutes (all minutes when none traded); close is the last
    minute's close; volume is the sum. A bucket without minutes does not exist."""
    if not len(minute_bars["ts_open"]):
        return minute_bars
    _check_minutes(minute_bars, "GRID_MISALIGNED")
    start = buckets(np.asarray(minute_bars["ts_open"], dtype=np.int64), step)
    first = np.nonzero(np.concatenate([[True], start[1:] != start[:-1]]))[0]
    o, h, lo, c, v = (np.asarray(minute_bars[name], dtype=np.int64) for name in COLUMNS[1:])
    if float(np.add.reduceat(v.astype(np.float64), first).max()) >= 2.0 ** 63 - 1024:
        raise refuse("VOLUME_OVERFLOW", "a bucket's volume would exceed int64")
    traded = v > 0
    any_traded = np.add.reduceat(traded.astype(np.int64), first) > 0
    big, small = np.iinfo(np.int64).max, np.iinfo(np.int64).min
    first_traded = np.minimum.reduceat(np.where(traded, np.arange(len(v)), big), first)
    last = np.concatenate([first[1:], [len(v)]]) - 1
    return {
        "ts_open": start[first],
        "open": o[np.where(any_traded, first_traded, first)],
        "high": np.where(any_traded, np.maximum.reduceat(np.where(traded, h, small), first),
                         np.maximum.reduceat(h, first)),
        "low": np.where(any_traded, np.minimum.reduceat(np.where(traded, lo, big), first),
                        np.minimum.reduceat(lo, first)),
        "close": c[last],
        "volume": np.add.reduceat(v, first),
    }


# Klines as Arrow tables

def archive_table(path: Path, period: str, low: int, high: int, step: int = MINUTE,
                  given: pa.Schema = KLINE_SCHEMA) -> pa.Table:
    """An archive's klines as `given` (open_time, open, high, low, close, volume, close_time, and what kline_flow adds),
    prices and volumes as the exchange's decimal strings; refused SOURCE_SHAPE unless every row is a closed kline of `step` inside the
    archive's own month or day `period`, [low, high) (checked before any trimming to a window, so a file in other
    units or of another period is never silently dropped)."""
    raw = sources.csv_bytes(path)
    header = raw.startswith(b"open_time")
    try:
        table = pcsv.read_csv(io.BytesIO(raw), read_options=pcsv.ReadOptions(
            column_names=None if header else list(sources.KLINE_COLUMNS)),
            convert_options=pcsv.ConvertOptions(include_columns=given.names,
                                                column_types={field.name: field.type for field in given}))
    except pa.ArrowInvalid as exc:
        raise refuse("SOURCE_SHAPE", f"{path}: rows do not parse as klines ({exc})", missing=(str(path),)) from exc
    table = table.select(given.names).cast(given)
    opens, closes = table["open_time"].to_numpy(), table["close_time"].to_numpy()
    bad = (opens < low) | (opens >= high) | (opens % step != 0) | (closes != opens + step - 1)
    if bad.any():
        at = int(opens[int(bad.argmax())])
        raise refuse("SOURCE_SHAPE", f"{path.name}: the row at {at} is no closed kline of its interval in {period}",
                     missing=(str(path.name),))
    return table


def rows_table(rows: list[tuple], given: pa.Schema = KLINE_SCHEMA) -> pa.Table:
    """REST kline rows (same tuple shape as archive rows) as a table of `given`, the leading columns of an archive's."""
    return pa.table([pa.array([row[index] for row in rows], field.type) for index, field in enumerate(given)],
                    schema=given)
