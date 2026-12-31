"""The WARMUP declaration and its history (docs/plans/r1-runtime-contract-20261110.zh.md, 3 and 5).

A source declares ``WARMUP = {period: bars}``: the history it needs before its first decision, per Binance kline
period. Every declared period is also one whose Binance klines it may subscribe to (``{id}-{period}-LAST-EXTERNAL``),
with 0 bars when it needs no history. At its start T the
runner requests, per period P with n > 0 bars, ``{id}-{P}-LAST-EXTERNAL`` over [floor(T, P) - n P,
floor(T, P) - 1 ms]: n adjacent bars, each stamped 1 ms before its bucket ends, the last 1 ms before floor(T, P).

``WARMUP`` may also hold ``FUNDING: n``: the n funding settlements the source needs before its first decision, the
last n settled at or before T (a settlement stamped T is known at T, and a start at T sees no live update of it).
Each is the native update a replay streams at its settlement (`funding_update`): rate, and ts_event, ts_init and
next_funding_ns at the settlement time, so the history is the same in replay (the export's settlements) and in Paper
and Live (Binance's public funding-rate history, which holds the archive's times and rates).
"""
from __future__ import annotations

from bisect import bisect_right
from decimal import Decimal

from nautilus_trader.model import BarType, FundingRateUpdate, InstrumentId

from engine import flow
from engine.config import KLINE_VOLUME_SHORT, MINUTE_NS, Refusal, Window, utc_text

PERIODS = {"1-MINUTE": 1, "3-MINUTE": 3, "5-MINUTE": 5, "15-MINUTE": 15, "30-MINUTE": 30, "1-HOUR": 60,
           "2-HOUR": 120, "4-HOUR": 240, "6-HOUR": 360, "8-HOUR": 480, "12-HOUR": 720, "1-DAY": 1440}  # minutes
# Binance's name of each period's interval (market.klines, market import-klines).
INTERVALS = {"1-MINUTE": "1m", "3-MINUTE": "3m", "5-MINUTE": "5m", "15-MINUTE": "15m", "30-MINUTE": "30m",
             "1-HOUR": "1h", "2-HOUR": "2h", "4-HOUR": "4h", "6-HOUR": "6h", "8-HOUR": "8h", "12-HOUR": "12h",
             "1-DAY": "1d"}
MILLISECOND_NS = 1_000_000
FUNDING = "FUNDING"  # WARMUP's key for the number of funding settlements


def _validated(strategy_class) -> dict:
    value = getattr(strategy_class, "WARMUP", {})
    if not isinstance(value, dict) or not all(
            isinstance(key, str) and (key in PERIODS or key == FUNDING) and type(count) is int and count >= 0
            for key, count in value.items()):
        raise Refusal("WARMUP_INVALID", f"WARMUP is {value!r}: a dict from Binance kline periods "
                                        f"({', '.join(PERIODS)}) to whole numbers of bars, and {FUNDING} to a whole "
                                        "number of funding settlements")
    return value


def declared(strategy_class) -> tuple[tuple[str, int], ...]:
    """The validated WARMUP declaration's kline periods as sorted (period, bars) pairs; WARMUP_INVALID otherwise."""
    value = _validated(strategy_class)
    return tuple(sorted(((key, count) for key, count in value.items() if key in PERIODS),
                        key=lambda item: PERIODS[item[0]]))


def declared_funding(strategy_class) -> int:
    """The number of funding settlements the validated WARMUP declares (0 without FUNDING)."""
    return _validated(strategy_class).get(FUNDING, 0)


def funding_update(instrument_id, settled_ns: int, rate) -> FundingRateUpdate:
    """The native update of one settlement as a replay streams it (market.write_funding): the rate as normalized
    decimal text, every stamp at the settlement."""
    exact = Decimal(format(Decimal(str(rate)).normalize(), "f"))
    return FundingRateUpdate(InstrumentId.from_str(str(instrument_id)), exact, settled_ns, settled_ns, None,
                             settled_ns)


def funding_history(updates, at_ns: int, count: int) -> list:
    """The last `count` of `updates` (ascending ts_event) settled at or before `at_ns`; fewer when fewer exist."""
    if count == 0:
        return []
    known = [update for update in updates if update.ts_event <= at_ns]
    return known[-count:]


def funding_start(stamps: list[int], count: int) -> int | None:
    """The first whole minute at or after which `count` of the settlements `stamps` (ascending ts_event) are known;
    None when fewer exist. Every later start holds them too."""
    if count == 0:
        return 0
    if len(stamps) < count:
        return None
    return -(-stamps[count - 1] // MINUTE_NS) * MINUTE_NS


def period_ns(period: str) -> int:
    return PERIODS[period] * MINUTE_NS


def bar_type(instrument_id, period: str) -> BarType:
    return BarType.from_str(f"{instrument_id}-{period}-LAST-EXTERNAL")


def klines_held(rows: list[dict], periods, start: int, end: int) -> int:
    """How many klines of the declared `periods` the exports hold with ts_init in [start, end), and how many of their
    trades and taker buys where the receipt counts these (--kline-flow): the replay streams them
    beside the minutes the receipts count, and no receipt counts them (read from the files at use); the earlier ones
    are warm-up histories only."""
    return sum(len(bar_stamps(row, period, start, end - 1)) + (
        len(flow.stamps(row, bar_type(row["instrument_id"], period), start, end - 1)) if "kline_flow" in row["counts"] else 0)
        for row in rows for period in periods)


def flow_lacking(row: dict, declared, trade_start: int, end: int) -> tuple[list[str], list[str]]:
    """Of the klines of the declared periods from the first of the history a start at `trade_start` receives up to `end`:
    (the periods and UTC months whose trades and taker buys (engine.flow) are not imported to their last kline read, the
    other klines without them, each by its open). An import fills a month in order, so two or more klines past its last
    row are still to come; Binance gives single ones no sound values (docs/plans/kline-taker-flow-20261224.zh.md)."""
    months, klines = [], []
    for period, count in declared:
        if period == "1-MINUTE":
            continue
        kind, first = bar_type(row["instrument_id"], period), history_range(trade_start, period, count)[0]
        held, read = set(flow.stamps(row, kind, first, end - 1)), dict[str, list[tuple[str, bool]]]()
        for stamp in bar_stamps(row, period, first, end - 1):
            opened = opened_text(stamp, period)
            read.setdefault(opened[:7], []).append((opened, stamp in held))
        for month, own in read.items():
            if not any(found for _, found in own[-2:]) and len(own) > 1:
                months.append(f"{row['symbol']} {period} {month}")
            else:
                klines += [f"{row['symbol']} {period} {opened}" for opened, found in own if not found]
    return months, klines


def short_klines(row: dict, declared, window_start: int, trade_start: int, end: int) -> tuple[list[tuple[str, float]], int]:
    """Of the klines flow_lacking reads: (those holding over KLINE_VOLUME_SHORT less volume than the export's minutes of
    them, each by its open and with the share it holds (#6231), how many open before `window_start`,
    from which the export holds minutes: not compared). One with a missing minute is neither, as at import."""
    import numpy as np
    periods = [(period, count) for period, count in declared if period != "1-MINUTE"]
    if not periods:
        return [], 0
    found, unknown = [], 0
    minutes, volumes, precision = bar_volumes(row, "1-MINUTE")
    total = np.concatenate([[0.0], np.cumsum(volumes)])
    for period, count in periods:
        stamps, volumes, _ = bar_volumes(row, period)
        inside = (stamps >= history_range(trade_start, period, count)[0]) & (stamps < end)
        stamps, volumes = stamps[inside], volumes[inside]
        low, high = (np.searchsorted(minutes, at, "right") for at in (stamps - period_ns(period), stamps))
        whole, summed = high - low == PERIODS[period], total[high] - total[low]
        unknown += int(np.count_nonzero(stamps - period_ns(period) + MILLISECOND_NS < window_start))
        # The export rounds each volume to the size step: half a step a bar is no shortfall.
        rounding = (PERIODS[period] + 1) * 0.5 * 10.0 ** -precision
        short = whole & (volumes + rounding < summed * (1 - KLINE_VOLUME_SHORT))
        found += [(f"{row['symbol']} {period} {opened_text(int(at), period)}", float(share))
                  for at, share in zip(stamps[short], volumes[short] / summed[short], strict=True)]
    return found, unknown


def absent_klines(row: dict, declared, trade_start: int, end: int) -> list[tuple[str, list[int]]]:
    """Of the klines flow_lacking reads, those the export lacks though it holds every minute of them: (the period, the UTC days
    they open on, as days since 1970) of each period with any. Without a whole bucket of minutes, whether Binance has one is not known."""
    import numpy as np
    minutes, found = bar_volumes(row, "1-MINUTE")[0], []
    minutes = minutes[minutes < end]
    for period, count in declared:
        if period == "1-MINUTE":
            continue
        step = period_ns(period)
        edges = np.arange(minutes[0] // step, minutes[-1] // step + 2) * step if len(minutes) else np.empty(0, np.int64)
        whole = edges[1:][np.diff(np.searchsorted(minutes, edges)) == PERIODS[period]] - MILLISECOND_NS
        absent = np.setdiff1d(whole[whole >= history_range(trade_start, period, count)[0]], bar_stamps(row, period))
        if len(absent):
            found.append((period, np.unique((absent - step + MILLISECOND_NS) // (1440 * MINUTE_NS)).tolist()))
    return found


def opened_text(stamp: int, period: str) -> str:
    """The open of the kline stamped `stamp`, as text to the minute."""
    return f"{utc_text(stamp + MILLISECOND_NS - period_ns(period))[:16]}Z"


def bar_volumes(row: dict, period: str):
    """(ts_event ascending, volume, size precision) of the contract's exported `period` bars."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as parquet
    tables = [parquet.read_table(path, columns=["ts_event", "volume"], partitioning=None) for path in bar_files(row, period)]
    if not tables:
        return np.empty(0, np.int64), np.empty(0), 0
    stamps, volumes = (np.concatenate(parts) for parts in zip(*(
        (table["ts_event"].to_numpy().astype(np.int64), table["volume"].cast(pa.float64()).to_numpy()) for table in tables), strict=True))
    order = np.argsort(stamps)
    return stamps[order], volumes[order], int(tables[0].schema.metadata[b"size_precision"])


def untraded(row: dict, month: str) -> bool:
    """Whether the export shows that its contract did not trade in the UTC month ("YYYY-MM"), whose metrics market.metrics.due
    then leaves out (#6601): no member month, and every minute of it the market day holds is in the window, none missing and
    none with volume. A month with no minutes, or not all in the window, may have traded."""
    import numpy as np
    stored, end = row["receipt"]["coverage"], row["receipt"]["end_ns"]
    bounds = stored["listing_delisting"]["data_bounds_proxy"]["last"]
    low, high = (int((np.datetime64(month) + np.timedelta64(step, "M")).astype("datetime64[ns]").astype(np.int64)) for step in (0, 1))
    if f"{month}-01" in stored["member_months"] or bounds is None or high > end <= bounds["last_open_ms"] * MILLISECOND_NS:
        return False
    stamps, volumes, _ = bar_volumes(row, "1-MINUTE")
    inside = (stamps >= low) & (stamps < high)
    return int(inside.sum()) * MINUTE_NS == min(high, end) - low and not volumes[inside].any()


EARLY = ("No open interest was required in this many UTC months before the contract's first stored minute: it listed later, or its "
         "earlier bars were never imported")


def metrics_due(row: dict, months: list[str], early: list[str]) -> list[str]:
    """Of `months` ("YYYY-MM") without a metrics file, those a replay refuses (#6601): not one that ends before the first minute
    the market stores of the contract, unless it is a member month, nor an untraded one. The former join `early`, listed in the
    result (EARLY): the export cannot tell a later listing from bars that were never imported."""
    import numpy as np
    stored = row["receipt"]["coverage"]
    bounds = stored["listing_delisting"]["data_bounds_proxy"]["last"]
    unlisted = [month for month in months if f"{month}-01" not in stored["member_months"] and bounds is not None and
                (np.datetime64(month) + np.timedelta64(1, "M")).astype("datetime64[ms]").astype(int) <= bounds["first_open_ms"]]
    if unlisted:
        early.append(f"{row['symbol']} {len(unlisted)} ({' to '.join(dict.fromkeys((unlisted[0], unlisted[-1])))})")
    return [month for month in months if month not in unlisted and not untraded(row, month)]


def bucket_start(at_ns: int, period: str) -> int:
    """floor(at, P): the start of the bucket holding `at` (every period divides a UTC day)."""
    step = period_ns(period)
    return at_ns // step * step


def bar_stamps(row: dict, period: str, start: int | None = None, end: int | None = None) -> list[int]:
    """The ts_event of the contract's exported `period` bars with ts_init in [start, end] (a catalog bar query's
    bounds), ascending: read from the export's files two columns at a time, never as Bars (#5395)."""
    import numpy as np
    import pyarrow.parquet as parquet
    parts = []
    for path in bar_files(row, period):
        table = parquet.read_table(path, columns=["ts_event", "ts_init"])
        stamps, init = (table[column].to_numpy().astype(np.int64) for column in ("ts_event", "ts_init"))
        held = np.ones(len(init), dtype=bool)
        if start is not None:
            held &= init >= start
        if end is not None:
            held &= init <= end
        parts.append(stamps[held])
    return np.sort(np.concatenate(parts)).tolist() if parts else []


def bar_files(row: dict, period: str) -> list:
    """The export's Catalog files of the contract's `period` bars, in order."""
    from pathlib import Path
    from urllib.parse import unquote
    name = str(bar_type(row["instrument_id"], period))
    return [path for path in sorted((Path(row["catalog_path"]) / "data" / "bars").glob("*/*.parquet"))
            if unquote(path.parent.name) == name]


def history_range(at_ns: int, period: str, count: int) -> tuple[int, int]:
    """[first, last] ts_event of the `count` bars of `period` a start at `at_ns` receives."""
    end = bucket_start(at_ns, period)
    return end - count * period_ns(period) + period_ns(period) - MILLISECOND_NS, end - MILLISECOND_NS


def adjacent(stamps: list[int], at_ns: int, period: str, count: int) -> bool:
    """True when the last `count` of `stamps` (ts_event, ascending) at or before floor(at, P) - 1 ms are adjacent
    and the last is exactly that instant."""
    first, last = history_range(at_ns, period, count)
    index = bisect_right(stamps, last)
    if count == 0:
        return True
    if index < count or stamps[index - 1] != last:
        return False
    return stamps[index - count] == first


def first_start(stamps: dict[str, list[int]], warmup: tuple[tuple[str, int], ...], earliest: int,
                end: int) -> int | None:
    """The first whole minute at or after `earliest` and before `end` at which every declared history is adjacent
    (`stamps`: each period's bar ts_event, ascending); None when there is none."""
    needed = [(period, count) for period, count in warmup if count > 0]
    first = -(-earliest // MINUTE_NS) * MINUTE_NS

    def starts(moment: int) -> bool:
        return first <= moment < end and all(adjacent(stamps[period], moment, period, count) for period, count in needed)

    if starts(first):  # the usual case, and the least candidate: no need to gather the others (#4792)
        return first
    candidates = {stamp + MILLISECOND_NS for period, _ in needed for stamp in stamps[period]
                  if first <= stamp + MILLISECOND_NS < end}
    return next((moment for moment in sorted(candidates) if starts(moment)), None)


def history_stamps(rows: list[dict], window: Window, strategy) -> dict[str, dict]:
    """Per contract, the ts_event of each longer period's bars a declared history can come from (engine.warmup):
    Binance's own klines. A contract piece holding no kline of a period gets none (a limitation);
    KLINE_INTERVAL_NOT_HELD when no contract holds one: the market lacks it. The one-minute history comes from the
    window's minutes, read a contract at a time as it is planned (plan_instances, #5395)."""
    needed = [period for period, _ in strategy.warmup if period != "1-MINUTE"]  # a kline subscribed alone too
    found = {str(row["instrument_id"]): {period: bar_stamps(row, period) for period in needed} for row in rows}
    for period in needed:
        if rows and not any(own[period] for own in found.values()):
            raise Refusal("KLINE_INTERVAL_NOT_HELD", kline_import_text(
                ", ".join(sorted({row["symbol"] for row in rows})), period, window, dict(strategy.warmup)[period]))
    return found


def kline_import_text(symbol: str, period: str, window: Window, count: int) -> str:
    """What a replay lacks and the import that gives it: the months from the first bar of the declared history at the
    trading start through the window's end."""
    interval = INTERVALS[period]
    first = history_range(window.trade_start_ns, period, count)[0] + MILLISECOND_NS - period_ns(
        period)  # the open of the history's first bar
    return (f"the export holds no {period} kline of {symbol}: the market does not hold the {interval} interval; "
            f"run `market import-klines --month YYYY-MM --intervals {interval}` for each month from {utc_text(first)[:7]} "
            f"through {utc_text(window.end_ns - 1)[:7]} (once held, market follow keeps it for every bar month)")
