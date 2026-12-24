"""Binance USD-M daily `metrics` archives: open interest and three long/short ratios, one row every five
minutes, stored as the archive gives them (market.import_metrics).

A row stamped `create_time` t describes t + 5 min (its open interest equals REST's at t + 5 min, measured
2026-10-31; docs/plans/binance-open-interest-input.zh.md), so nothing in it is known before then; the
exporter, not the import, applies the visibility rule. The archive's taker volume ratio (a trade aggregate)
and open interest value (open interest times an exchange price snapshot) are not stored.

Each contract's month is one data file, written under the import lock. An import adds the days of the month the
file does not hold, through the last closed UTC day, and keeps the stored rows as they are: the archive carries no
sequence to check across an interruption. A file without rows is a month Binance published no archive of for a member
contract, though it did for others (`_import`): asked for and absent, where no file is a month not imported.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
import io
from pathlib import Path
import time
import zipfile
import zlib

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from market import files, importers, schema, sources, store
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


COLUMNS = ("create_time", "symbol", "sum_open_interest", "sum_open_interest_value", "count_toptrader_long_short_ratio",
           "sum_toptrader_long_short_ratio", "count_long_short_ratio", "sum_taker_long_short_vol_ratio")
RATIOS = schema.METRICS_VALUES[1:]
STEP = 300_000  # one row every five minutes
SCALE = 16  # the most decimals an archive has used (2022); the metrics columns are decimal128(38, 16)


def ratio(text: str, label: str) -> str:
    """A long/short ratio as its column holds it: the archive wrote some to 17 decimals until mid-2023, rounded half-up to
    SCALE (the owner's decision, 2026-12-24); any other text as `exact` gives or refuses it."""
    try:
        with localcontext(prec=100, rounding=ROUND_HALF_UP):
            value = Decimal(text)
            if value.is_finite() and int(value.as_tuple().exponent) < -SCALE and -SCALE <= value.adjusted() < 38 - SCALE:
                text = format(value.quantize(Decimal(1).scaleb(-SCALE)), "f")
    except InvalidOperation:
        pass  # exact names it
    return exact(text, label)


def exact(text: str, label: str) -> str:
    """The source's decimal text as a decimal128(38, SCALE) column holds it exactly; never rounded."""
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise refuse("SOURCE_SHAPE", f"{label}: {text!r} is not a decimal", missing=(label,)) from exc
    if not value.is_finite() or value < 0:
        raise refuse("SOURCE_SHAPE", f"{label}: {text!r} is not a finite non-negative decimal", missing=(label,))
    # Trailing zeros counted from the digits: normalize() would round under the context (1E-1000000000 is 0).
    _, digits, exponent = value.as_tuple()
    figures = "".join(map(str, digits))
    decimals = -int(exponent) - (len(figures) - len(figures.rstrip("0")))
    if value and (value.adjusted() >= 38 - SCALE or decimals > SCALE):
        raise refuse("SCALE_LOSS", f"{label}: {text!r} does not fit decimal128(38, {SCALE}) exactly",
                     missing=(label,))
    return format(value, "f")


def rows(path: Path, symbol: str, day: str) -> tuple[list[tuple], dict]:
    """One day's rows in time order, and its readings: rows kept, identical repeats merged, empty ratios."""
    label = f"{symbol} {day}"
    low = clock.day_ms(date.fromisoformat(day))
    found: dict[int, tuple] = {}
    repeated = 0
    empty = dict.fromkeys(RATIOS, 0)
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != 1:
                raise ValueError(f"expected one CSV, found {names}")
            with archive.open(names[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8", newline="") as stream:
                reader = csv.reader(stream)
                if next(reader, None) != list(COLUMNS):
                    raise ValueError("the header is not the metrics columns")
                for row in reader:
                    if len(row) != len(COLUMNS):
                        raise ValueError(f"expected {len(COLUMNS)} columns, found {len(row)}")
                    item = dict(zip(COLUMNS, row, strict=True))
                    moment = int(datetime.strptime(item["create_time"], "%Y-%m-%d %H:%M:%S").replace(
                        tzinfo=UTC).timestamp() * 1000)
                    if item["symbol"] != symbol:
                        raise ValueError(f"a row names {item['symbol']!r}")
                    if moment % STEP or not low <= moment < low + sources.DAY:
                        raise ValueError(f"create_time {item['create_time']} is off the five-minute grid of its day")
                    if not item["sum_open_interest"]:
                        raise ValueError(f"create_time {item['create_time']} has no open interest")
                    value = (symbol, moment, exact(item["sum_open_interest"], label + " sum_open_interest"),
                             *(ratio(item[name], f"{label} {name}") if item[name] else None for name in RATIOS))
                    if moment in found:
                        if found[moment] != value:
                            raise refuse("SOURCE_SHAPE", f"{label}: two rows at {item['create_time']} differ",
                                         missing=(label,))
                        repeated += 1
                        continue
                    found[moment] = value
                    for name in RATIOS:
                        empty[name] += not item[name]
    except (ValueError, csv.Error, UnicodeError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise refuse("SOURCE_SHAPE", f"{label}: rows do not parse as metrics ({exc})", missing=(label,)) from exc
    readings = {"rows": len(found), "repeated_rows": repeated, "empty": empty}
    return [found[moment] for moment in sorted(found)], readings


def stored_days(market: files.Market, symbols: list[str] | None = None, first: date | None = None,
                until: date | None = None) -> dict[str, dict[date, set[date]]]:
    """{contract: {month: the days its file holds rows of}} (of `symbols`, of the months meeting [first, until)): a file as
    long as its month's grid is known whole by its footer, only a shorter one is read."""
    low, high = (clock.day_ms(day) if day else None for day in (first, until))
    found: dict[str, dict[date, set[date]]] = {}
    for entry in files.entries(market, "metrics", symbols, low, high):
        source, start = files.file_source(market, entry), clock.ms_day(entry.start_ms)
        whole = clock.month_days(start)
        if pq.read_metadata(source if isinstance(source, str) else pa.BufferReader(source)).num_rows == len(whole) * (sources.DAY // STEP):
            days = set(whole)
        else:
            days = {clock.ms_day(day * sources.DAY) for batch in files.file_batches(source, schema.METRICS, columns=["create_time"])
                    for day in np.unique(batch.column("create_time").to_numpy(zero_copy_only=False) // sources.DAY).tolist()}
        found.setdefault(str(entry.symbol), {})[start] = days
    return found


def held_days(market: files.Market, symbol: str, month: date | None = None) -> set[date]:
    """The days `symbol` holds rows of, in `month` or at all."""
    return set().union(*stored_days(market, [symbol], month, clock.next_month(month) if month else None).get(symbol, {}).values())


def import_month(profile: dict, month: date, cache: Path, symbols: list[str] | None = None, log=print,
                 first: date | None = None) -> dict:
    """market.import_metrics: add each contract's days of `month` (from `first`) not yet held, through the last closed
    UTC day, one file per contract (default: the month's universe members; importers.import_contracts). A refused
    contract leaves the earlier contracts' files in place; its refusal names them."""
    def bounds(month: date) -> tuple[int, int]:
        start, end = importers.month_bounds(month)
        if start >= end:
            raise refuse("MONTH_INVALID", f"{month:%Y-%m} has no closed UTC day yet", missing=(f"{month:%Y-%m}",))
        return start if first is None else max(start, clock.day_ms(first)), end

    def run(market: files.Market, scope: list[str] | None, start: int, end: int) -> dict:
        if scope is None:
            scope = sorted(store._members(market, month))
            if not scope:
                raise refuse("UNIVERSE_UNKNOWN",
                             f"{month:%Y-%m} has no universe members in the market; import its bars first or name "
                             "--symbols", missing=(f"{month:%Y-%m}",))
        per_symbol: dict[str, dict] = {}
        for symbol in scope:
            try:
                per_symbol[symbol] = _import(market, month, start, end, cache, symbol, log)
            except Refusal as exc:
                importers.reraise_naming(exc, symbol, list(per_symbol))
        return {"per_symbol": per_symbol}
    return importers.import_contracts(profile, month, symbols, bounds, run, "the market holds no bars yet")


def _import(market: files.Market, month: date, start: int, end: int, cache: Path, symbol: str, log) -> dict:
    """One contract's published days in [start, end) the file does not hold, added to the stored rows."""
    label = f"{month:%Y-%m}"
    held = held_days(market, symbol, month)
    days = [day for at in range(start, end, sources.DAY) if (day := clock.ms_day(at)) not in held]
    if not days:
        raise refuse("MONTH_EXISTS",
                     f"the market already holds every closed day of {label} metrics of {symbol}", missing=(label,))
    found = {day: path for day in days
             if (path := sources.published(cache, sources.metrics_key(symbol, day.isoformat()))) is not None}
    if not found:
        if days == clock.month_days(month) and _never_published(market, month, symbol):
            files.place(market, [files.write_file(market, "metrics", month, symbol, [])])
            log(f"{symbol} {label}: Binance published no metrics archive")
            return {"from": days[0].isoformat(), "through": clock.next_month(month).isoformat(), "readings": {},
                    "unpublished": [day.isoformat() for day in days], "rows": 0}
        raise refuse("ARCHIVE_NOT_PUBLISHED", f"{symbol}: no metrics archive of {days[0]}..{days[-1]} is published",
                     missing=(symbol,))
    # A day missing within SETTLE_DAYS may still be published: the days after it wait, so a market day through them cannot
    # read a hole that fills in later. Older than that it is a hole the archive left.
    settled = datetime.now(UTC).date() - timedelta(days=sources.SETTLE_DAYS)
    waiting = [day for day in days if day not in found and day < max(found) and day >= settled]
    if waiting:
        found = {day: path for day, path in found.items() if day < waiting[0]}
        if not found:
            raise refuse("ARCHIVE_NOT_PUBLISHED",
                         f"{symbol}: the metrics archive of {waiting[0]} is not published yet; the days after it wait",
                         missing=(symbol,))
    readings, new = {}, []
    for day in sorted(found):
        kept, readings[day.isoformat()] = rows(found[day], symbol, day.isoformat())
        if kept:
            new.append(batch(kept))
        log(f"{symbol} {day}: {len(kept)} metrics rows")
    stored = list(files.scan(market, None, "metrics", [symbol], clock.day_ms(month),
                             clock.day_ms(clock.next_month(month))))
    merged = pa.Table.from_batches(stored + new, schema.METRICS.schema).sort_by(
        [(name, "ascending") for name in schema.METRICS.key]).combine_chunks()
    written = files.write_file(market, "metrics", month, symbol, merged.to_batches())
    files.place(market, [written])
    return {"from": min(found).isoformat(), "through": (max(found) + timedelta(days=1)).isoformat(),
            "readings": readings, "unpublished": [day.isoformat() for day in days if day not in found and day < max(found)],
            "rows": sum(item.num_rows for item in new)}


def _never_published(market: files.Market, month: date, symbol: str) -> bool:
    """Whether a month none of whose archives is published is written as a file without rows: it ended more than SETTLE_DAYS
    ago, the contract was a member then, no file is held yet, and another contract holds rows of it (before Binance's
    first metrics archives nobody does, and the month stays not imported)."""
    held = files.entries(market, "metrics", None, clock.day_ms(month), clock.day_ms(clock.next_month(month)))
    return ((datetime.now(UTC).date() - clock.month_days(month)[-1]).days > sources.SETTLE_DAYS
            and symbol in store._members(market, month) and symbol not in {entry.symbol for entry in held}
            and any(files.last_time(market, entry) is not None for entry in held))


def batch(found: list[tuple]) -> pa.RecordBatch:
    """rows()'s tuples as rows of the metrics table: the decimal texts exactly, empty ratios as nulls."""
    layout = schema.METRICS.schema
    return pa.RecordBatch.from_arrays(
        [pa.array([row[0] for row in found], pa.string()), pa.array([row[1] for row in found], pa.int64()),
         *(pa.array([None if row[index] is None else Decimal(row[index]) for row in found], layout.field(index).type)
           for index in range(2, len(layout)))], schema=layout)


# The metrics table's columns and the public endpoint (and its field) each comes from, as engine.metrics reads them.
ENDPOINTS = {"sum_open_interest": ("openInterestHist", "sumOpenInterest"),
             "count_toptrader_long_short_ratio": ("topLongShortAccountRatio", "longShortRatio"),
             "sum_toptrader_long_short_ratio": ("topLongShortPositionRatio", "longShortRatio"),
             "count_long_short_ratio": ("globalLongShortAccountRatio", "longShortRatio")}
PAGE = 500
DESCRIBES_MS = 5 * sources.MINUTE  # REST stamps a row at the archive's create_time + 5 min (engine.metrics)


def rest_metrics(symbol: str, start_ms: int, end_ms: int, patient: bool = True) -> list[tuple]:
    """market.rest_metrics: the rows with create_time in [start_ms, end_ms) from the public futures/data endpoints
    (the last 30 days only), as market.metrics.rows gives an archive's: (symbol, create_time, open interest, the three
    ratios) as decimal texts, a ratio REST lacks None; a row without open interest is left out, as no archive row
    lacks it."""
    sources.check_symbol(symbol)
    found: dict[int, dict[str, str]] = {}
    for name, (endpoint, field) in ENDPOINTS.items():
        cursor, last = start_ms + DESCRIBES_MS, end_ms + DESCRIBES_MS - 1
        while cursor <= last:
            page = sources._rest(f"/futures/data/{endpoint}", {"symbol": symbol, "period": "5m", "startTime": cursor,
                                                                "endTime": last, "limit": PAGE}, patient)
            if not isinstance(page, list):
                raise refuse("SOURCE_SHAPE", f"{endpoint} for {symbol} did not answer a list", missing=(symbol,))
            if not page:
                break
            for item in page:
                if not isinstance(item, dict) or not str(item.get("timestamp", "")).isdigit():
                    raise refuse("SOURCE_SHAPE", f"{endpoint} for {symbol}: {item!r} has no timestamp",
                                 missing=(symbol,))
                created = int(item["timestamp"]) - DESCRIBES_MS
                if start_ms <= created < end_ms and item.get(field) not in (None, ""):
                    found.setdefault(created, {})[name] = str(item[field])
            following = int(page[-1]["timestamp"]) + 1
            if following <= cursor:
                break
            cursor = following
    return [(symbol, created, exact(values["sum_open_interest"], f"{symbol} sum_open_interest"),
             *(ratio(values[name], f"{symbol} {name}") if name in values else None
               for name in RATIOS))
            for created, values in sorted(found.items()) if "sum_open_interest" in values]


# The metrics pool's history (market.follow)

SECONDS = 3600  # the longest one round starts a group of contracts for: a round is stuck after follow.STALE
GROUP = 50  # contracts a download and an import take together
WORKERS = 16  # archives downloaded side by side (measured 2026-12-24: about 246 a second, 11 KB each)


def _download(cache: Path, wanted: dict[str, list[date]]) -> dict[tuple[str, date], Path | Exception | None]:
    """The archive of each contract's days, in the cache before any import takes the lock: its path, None when Binance has
    not published it, or its failure. Nothing more is asked once the source cannot be reached."""
    down: list[Exception] = []

    def fetch(item: tuple[str, date]) -> Path | Exception | None:
        if down:
            return down[0]
        try:
            return sources.published(cache, sources.metrics_key(item[0], item[1].isoformat()))
        except Exception as exc:
            if getattr(exc, "code", None) == "SOURCE_UNREACHABLE":
                down.append(exc)
            return exc
    items = [(symbol, day) for symbol, days in wanted.items() for day in days]
    with ThreadPoolExecutor(WORKERS) as pool:
        return dict(zip(items, pool.map(fetch, items), strict=True))


def backfill(profile: dict, members: dict[date, list[str]], first: date, today: date, cache: Path, unpublished: set[tuple[str, date]],
             skipped: dict[tuple[str, str], list[date]], log, entry: dict, failed: Callable[[Exception], str],
             superseded: Callable[[], bool]) -> None:
    """The metrics from `first` that the `members` of each stored month but the newest (kept daily) lack, newest month first,
    for SECONDS. `failed(failure)`: "retry" (a later round asks the contract again), "contract" (`skipped` in that month until
    the service restarts) or else the backfill ends. It leaves the rest to a later round (`entry`'s left, contract
    months) too once the round is `superseded` or the source cannot be reached. An `unpublished` day is not asked for again."""
    until, newest = time.monotonic() + SECONDS, max(members, default=None)
    entry["left"] = 0
    stored = stored_days(files.open_market(profile, "reader"))

    def refused(symbol: str, exc: Exception) -> bool:
        """Leave or skip one contract's month; False when the backfill ends."""
        if (action := failed(exc)) == "retry":
            entry["left"] += 1
        elif action == "contract":
            skipped.setdefault(("metrics_history", symbol), []).append(month)
            log(f"{symbol} {month:%Y-%m}: no metrics: {exc}")
        return action in ("retry", "contract")

    for month in sorted((at for at in members if first < clock.next_month(at) and at != newest), reverse=True):
        whole, due = clock.month_days(month), {}
        others = any(months.get(month) for months in stored.values())
        for symbol in sorted(members[month]):
            held = stored.get(symbol, {}).get(month, set())
            days = [day for day in whole if first <= day < today and day not in held and (symbol, day) not in unpublished]
            if days and month not in skipped.get(("metrics_history", symbol), ()):
                due[symbol] = days
        for at in range(0, len(due), GROUP):
            wanted = dict(list(due.items())[at:at + GROUP])
            if time.monotonic() >= until or superseded():
                entry["left"] += len(wanted)
                continue
            found, ready = _download(cache, wanted), {}
            for symbol, days in wanted.items():
                if exc := next((item for day in days if isinstance(item := found[symbol, day], Exception)), None):
                    if getattr(exc, "code", None) == "SOURCE_UNREACHABLE":
                        until = 0.0
                    if not refused(symbol, exc):
                        return
                    continue
                gone = [day for day in days if found[symbol, day] is None]
                settled = [day for day in gone if (today - day).days > sources.SETTLE_DAYS]
                unpublished.update((symbol, day) for day in settled)
                entry["left"] += len(gone) > len(settled)
                if len(gone) < len(days):
                    ready[symbol] = {day for day in days if day not in gone}
            others = others or bool(ready)
            if not _import_group(profile, month, cache, ready, first, entry, refused):
                return
            for symbol in wanted:  # a contract no longer followed is in no listing the cache's eviction reads
                for day in wanted[symbol]:
                    sources.forget(cache, sources.metrics_key(symbol, day.isoformat()))
        # Once others hold the month: contracts without one archive of it, whichever round or step (follow._round_metrics)
        # asked for the last of its days, are stored so (_never_published).
        for symbol in members[month] if others and first <= month else ():
            if (month in stored.get(symbol, {}) or month in skipped.get(("metrics_history", symbol), ())
                    or any((symbol, day) not in unpublished for day in whole)):
                continue
            try:
                import_month(profile, month, cache, [symbol], log=log)
            except Exception as exc:
                if getattr(exc, "code", None) != "ARCHIVE_NOT_PUBLISHED":  # else nobody holds rows of the month: not imported
                    unpublished.difference_update((symbol, day) for day in whole)
                    if not refused(symbol, exc):
                        return
        if due:
            log(f"metrics history {month:%Y-%m}: {len(due)} contracts asked for, {entry['rows']} rows this round")


def _import_group(profile: dict, month: date, cache: Path, ready: dict[str, set[date]], first: date, entry: dict,
                  refused: Callable[[str, Exception], bool]) -> bool:
    """Import the downloaded days of the `ready` contracts' month in one call, then each alone that a refusal left out (the rows of those
    written before it are not counted); False when the backfill ends (`refused`)."""
    groups = [list(ready)] if ready else []
    while groups:
        group = groups.pop(0)
        try:
            entry["rows"] += import_month(profile, month, cache, group, log=lambda line: None, first=first)["rows"]
        except Exception as exc:
            if len(group) > 1:
                held = stored_days(files.open_market(profile, "reader"), group, month, clock.next_month(month))
                groups += [[symbol] for symbol in group if not held.get(symbol, {}).get(month, set()) & ready[symbol]]
            elif not refused(group[0], exc):
                return False
    return True
