"""Binance USD-M daily `metrics` archives: open interest and three long/short ratios, one row every five
minutes, stored as the archive gives them (market.import_metrics).

`create_time` is stored as the archive gives it: REST's timestamp of the row today, 5 minutes before it in the files of other
times (#6272); the exporter, not the import, applies the visibility rule (market.writers). The archive's taker volume ratio (a trade aggregate)
and open interest value (open interest times an exchange price snapshot) are not stored.

Each contract's month is one row group of the month's file. An import adds the days of the month the market
does not hold, through the last closed UTC day, and keeps the stored rows as they are: the archive carries no
sequence to check across an interruption. It gathers them first and writes the file once for all its contracts, under the
import lock. A contract the file names in files.NONE is one due in the month (`due`) of which Binance has published nothing
usable, though it has of others: asked for and absent, where one the file does not hold is a month not imported.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
import io
from pathlib import Path
import time
import zipfile
import zlib

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from market import files, importers, klines, schema, sources, universe, writers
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
    """One day's usable rows in time order, and its readings: rows kept, identical repeats merged, rows dropped, empty
    ratios. Dropped: a row off the day's five-minute grid, without open interest (empty or 0, where REST gives no row), with a
    number its column cannot hold, or whose create_time another row gives other values. SOURCE_SHAPE for a file that is
    not the contract's metrics."""
    label = f"{symbol} {day}"
    low = clock.day_ms(date.fromisoformat(day))
    found: dict[int, tuple] = {}
    differing: set[int] = set()
    read = repeated = 0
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
                    if item["symbol"] != symbol:
                        raise ValueError(f"a row names {item['symbol']!r}")
                    read += 1
                    value = _row(item, symbol, low, label)
                    if value is None:
                        continue
                    if found.setdefault(value[1], value) != value:
                        differing.add(value[1])
                    elif found[value[1]] is not value:
                        repeated += 1
    except (ValueError, csv.Error, UnicodeError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise refuse("SOURCE_SHAPE", f"{label}: rows do not parse as metrics ({exc})", missing=(label,)) from exc
    kept = [found[moment] for moment in sorted(found.keys() - differing)]
    return kept, {"rows": len(kept), "repeated_rows": repeated, "dropped_rows": read - len(kept) - repeated,
                  "empty": {name: sum(row[index] is None for row in kept) for index, name in enumerate(RATIOS, start=3)}}


def _row(item: dict[str, str], symbol: str, low: int, label: str) -> tuple | None:
    """An archive row as `rows` keeps it, or None."""
    try:
        moment = int(datetime.strptime(item["create_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp() * 1000)
        interest = exact(item["sum_open_interest"], label + " sum_open_interest")
        ratios = [ratio(item[name], f"{label} {name}") if item[name] else None for name in RATIOS]
    except (ValueError, Refusal):
        return None
    usable = moment % STEP == 0 and low <= moment < low + sources.DAY and Decimal(interest) > 0
    return (symbol, moment, interest, *ratios) if usable else None


def day_rows(cache: Path, symbol: str, day: date, log) -> tuple[list[tuple], dict] | None:
    """`rows` of the day's archive; None when Binance has published nothing usable: no archive, one that is not its checksum's
    or not metrics, or no usable row. The one meaning of "no data" (docs/plans/metrics-one-rule-20261224.zh.md): the cache
    then keeps no file, so that a later round asks again."""
    key = sources.metrics_key(symbol, day.isoformat())
    try:
        path = sources.published(cache, key)
        if path is None:
            return None
        found = rows(path, symbol, day.isoformat())
        if found[0]:
            return found
        log(f"{symbol} {day}: no usable metrics row")
    except Refusal as exc:
        if exc.code not in ("SOURCE_SHAPE", "CHECKSUM_MISMATCH"):
            raise
        log(f"{symbol} {day}: unusable metrics archive: {exc}")
    sources.forget(cache, key)
    return None


def stored_days(market: files.Market, symbols: list[str] | None = None, first: date | None = None,
                until: date | None = None, table: str = "metrics") -> dict[str, dict[date, set[date]]]:
    """{contract: {month: the days it holds rows of}} (of `symbols`, of the months meeting [first, until)): as many rows as
    the month's grid are known whole by the footer, only fewer are read. Of `table`, one of 5-minute rows."""
    low, high = (clock.day_ms(day) if day else None for day in (first, until))
    found: dict[str, dict[date, set[date]]] = {}
    time, short = schema.TABLES[table].time, []
    for entry in files.entries(market, table, symbols, low, high):
        assert entry.held is not None
        whole = clock.month_days(clock.ms_day(entry.start_ms))
        days = set(whole) if entry.held.rows == len(whole) * (sources.DAY // STEP) else set()
        found.setdefault(str(entry.symbol), {})[whole[0]] = days
        if entry.held.rows and not days:
            short.append(entry)
    for entry, batch in files.contract_batches(market, short, [time]):
        found[str(entry.symbol)][clock.ms_day(entry.start_ms)] |= {
            clock.ms_day(day * sources.DAY) for day in np.unique(batch.column(time).to_numpy(zero_copy_only=False) // sources.DAY).tolist()}
    return found


def held_days(market: files.Market, symbol: str, month: date | None = None) -> set[date]:
    """The days `symbol` holds rows of, in `month` or at all."""
    return set().union(*stored_days(market, [symbol], month, clock.next_month(month) if month else None).get(symbol, {}).values())


def due(market: files.Market, members: dict[date, list[str]], low: date, high: date | None = None,
        symbols: list[str] | None = None) -> dict[date, dict[str, date]]:
    """{month: {contract: its first day due}}: the `members` of each month from its first day and, in the months meeting [low,
    high), every other contract (of `symbols`) from its first day with volume there by its stored klines, as a replay trades a
    contract from its listing or resumption on, before it is a member. One with klines but no volume, delisted, is not due."""
    found = {month: dict.fromkeys(names, month) for month, names in members.items()}
    traded: dict[tuple[date, str], int] = {}
    others = [entry for entry in files.entries(market, "kline", symbols, clock.day_ms(low), clock.day_ms(high) if high else None)
              if entry.symbol not in found.get(clock.ms_day(entry.start_ms), ())]
    for entry, batch in files.contract_batches(market, others, ["ts_open", "volume"]):
        at = pc.min(batch.filter(pc.greater(batch.column("volume"), 0)).column("ts_open")).as_py()
        if at is not None:
            key = clock.ms_day(entry.start_ms), str(entry.symbol)
            traded[key] = min(at, traded.get(key, at))
    for (month, symbol), at in traded.items():
        found.setdefault(month, {})[symbol] = clock.ms_day(at)
    return found


@dataclass(frozen=True)
class Gathered:
    """What `gather` found of one contract's month that the market lacks, not yet written."""
    rows: pa.Table  # none: Binance has published nothing usable
    report: dict
    basis: files.Basis
    refusal: Refusal | None = None  # without rows: what an import of it is refused with when no contract holds rows of the month


def import_month(profile: dict, month: date, cache: Path, symbols: list[str] | None = None, log=print,
                 first: Mapping[str, date] | date | None = None, refused: Callable[[str, Exception], bool] | None = None) -> dict:
    """market.import_metrics: add each contract's days of `month` (from `first`) not yet held, through the last closed
    UTC day, all in one write (default: every contract due in the month; importers.import_contracts), none before the
    contract's first day due (`due`). A contract refused with a code of importers.RECURRING leaves the others
    imported, any other failure ends it once those gathered are written; the refusal names them. With `refused(contract, failure)` that takes it instead, and whether the others go on: all but one failure of
    the whole call."""
    def bounds(month: date) -> tuple[int, int]:
        start, end = importers.month_bounds(month)
        if start >= end:
            raise refuse("MONTH_INVALID", f"{month:%Y-%m} has no closed UTC day yet", missing=(f"{month:%Y-%m}",))
        return start if not isinstance(first, date) else max(start, clock.day_ms(first)), end

    def run(market: files.Market, scope: list[str] | None, start: int, end: int) -> dict:
        since = due(market, {month: sorted(universe.stored_members(market, month))}, month, clock.next_month(month), scope).get(month, {})
        if scope is None:
            scope = sorted(since)
            if not scope:
                raise refuse("UNIVERSE_UNKNOWN",
                             f"{month:%Y-%m} has no universe members or traded klines in the market; import its bars first or name "
                             "--symbols", missing=(f"{month:%Y-%m}",))
        per_symbol: dict[str, dict] = {}
        stopped: list[tuple[str, Exception]] = []
        whole: Refusal | None = None  # one that holds every day already: it keeps no other from its days
        left, ended = list(scope), False
        while left and not ended:  # again for one another import changed meanwhile
            found: dict[str, Gathered] = {}
            for symbol in left:
                begin = max(start, clock.day_ms(first[symbol])) if isinstance(first, Mapping) and symbol in first else start
                try:
                    found[symbol] = gather(market, month, begin, end, cache, symbol, since.get(symbol), log)
                except Exception as exc:
                    if refused is not None:
                        if not refused(symbol, exc):
                            break
                    elif getattr(exc, "code", None) == "MONTH_EXISTS":
                        whole = exc  # type: ignore[assignment]
                        if symbols is not None:
                            log(str(exc))
                    elif getattr(exc, "code", None) == "ARCHIVE_NOT_PUBLISHED":
                        found[symbol] = Gathered(schema.METRICS.schema.empty_table(), {}, files.Basis(market), exc)  # type: ignore[arg-type]
                    else:
                        ended = getattr(exc, "code", None) not in importers.RECURRING
                        stopped.insert(0 if ended else len(stopped), (symbol, exc))
                        if ended:
                            break
            left, unpublished = write(market, month, found, log)
            for symbol, refusal in unpublished.items():
                if refused is None:
                    stopped.append((symbol, refusal))
                else:
                    refused(symbol, refusal)
            per_symbol.update({symbol: own.report for symbol, own in found.items() if symbol not in left and symbol not in unpublished})
        if stopped:
            (symbol, failure), *others = stopped
            importers.reraise_naming(failure, symbol, list(per_symbol), others)
        if whole and not per_symbol:
            raise whole
        return {"per_symbol": per_symbol}
    return importers.import_contracts(profile, month, symbols, bounds, run, "the market holds no bars yet", locked=False)


def gather(market: files.Market, month: date, start: int, end: int, cache: Path, symbol: str, since: date | None, log) -> Gathered:
    """One contract's published days in [start, end), from its first due (`since`; None: not due), the market does not hold."""
    label = f"{month:%Y-%m}"
    start = max(start, clock.day_ms(since)) if since else start
    basis = files.Basis(market)
    stored = basis.read("metrics", month, lambda: files.month_rows(market, "metrics", month, [symbol])[symbol])
    held = {clock.ms_day(int(day) * sources.DAY) for day in np.unique(stored.column("create_time").to_numpy() // sources.DAY)}
    days = [day for at in range(start, end, sources.DAY) if (day := clock.ms_day(at)) not in held]
    if not days:
        raise refuse("MONTH_EXISTS",
                     f"the market already holds every closed day of {label} metrics of {symbol}", missing=(label,))
    found = {day: usable for day in days if (usable := day_rows(cache, symbol, day, log)) is not None}
    # A day missing within SETTLE_DAYS may still be published: the days after it wait, so a market day through them cannot
    # read a hole that fills in later. Older than that it is a hole the archive left.
    settled = datetime.now(UTC).date() - timedelta(days=sources.SETTLE_DAYS)
    waiting = [day for day in days if day not in found and day < max(found, default=day) and day >= settled]
    if waiting:
        found = {day: usable for day, usable in found.items() if day < waiting[0]}
    if not found:
        refusal = refuse("ARCHIVE_NOT_PUBLISHED",
                         f"{symbol}: the metrics archive of {waiting[0]} is not published yet; the days after it wait" if waiting else
                         f"{symbol}: no usable metrics archive of {days[0]}..{days[-1]} is published", missing=(symbol,))
        if not since or days[0] > since or stored.num_rows:
            raise refusal
        return Gathered(stored, {"from": days[0].isoformat(), "through": (days[-1] + timedelta(days=1)).isoformat(), "readings": {},
                                 "unpublished": [day.isoformat() for day in days], "rows": 0}, basis, refusal)
    readings, new = {}, []
    for day in sorted(found):
        kept, readings[day.isoformat()] = found[day]
        new.append(batch(kept))
        log(f"{symbol} {day}: {len(kept)} metrics rows")
    rows = files.contract_rows("metrics", month, symbol, new)
    return Gathered(rows, {"from": min(found).isoformat(), "through": (max(found) + timedelta(days=1)).isoformat(),
                           "readings": readings, "unpublished": [day.isoformat() for day in days if day not in found and day < max(found)],
                           "rows": rows.num_rows}, basis)


def write(market: files.Market, month: date, found: dict[str, Gathered], log) -> tuple[list[str], dict[str, Refusal]]:
    """Add what was gathered of each contract to the month's file, all at once under the import lock: (the contracts left out,
    whose rows another import changed meanwhile, {contract: refusal} of those without rows that stay not imported).

    A month without a usable archive, asked for from the contract's first day due in it, is written as asked for and absent
    (files.NONE), so that a replay runs through it, once another contract holds rows of the month (else the cause is no one
    contract's: the month stays not imported). Not only once settled: the market's newest day may reach the month before. It
    moves that day no further (files.followed_metrics), and a day published later goes in as into any month."""
    if not found:
        return [], {}
    with files.lock(market):
        moved = [symbol for symbol, own in found.items() if not own.basis.stands()]
        entries = {str(entry.symbol): entry for entry in files.entries(
            market, "metrics", None, clock.day_ms(month), clock.day_ms(clock.next_month(month)))}
        others = any(own.rows.num_rows for own in found.values()) or any(entry.held and entry.held.rows for entry in entries.values())
        absent, refusals = [], {}
        for symbol, own in found.items():
            if own.refusal is not None and symbol not in moved:
                if own.report and others and symbol not in entries:
                    absent.append(symbol)
                    log(f"{symbol} {month:%Y-%m}: Binance has published no usable metrics to import yet")
                else:
                    refusals[symbol] = own.refusal
        rows = {symbol: found[symbol].rows for symbol in absent}
        for symbol, stored in files.month_rows(market, "metrics", month, [
                symbol for symbol, own in found.items() if own.refusal is None and symbol not in moved]).items():
            rows[symbol] = pa.concat_tables([stored, found[symbol].rows]).sort_by("create_time").combine_chunks()
        if rows:
            files.place(market, [files.write_contracts(market, "metrics", month, rows)])
    return moved, refusals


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


def archived_ratio(item: dict) -> str | None:
    """The unrounded account ratio of a REST row, as an archive holds it: market.writers.shown_ratio of it is the
    longShortRatio REST shows, the quotient of its two 4-decimal shares. Shares that add up to 1.0001 were both half a
    unit lower and rounded up, which the shown ratio alone no longer tells (#6410). None where the short share is 0.0000,
    as shown_ratio gives; the shown ratio itself of a row without shares."""
    try:
        long, short = Decimal(str(item["longAccount"])), Decimal(str(item["shortAccount"]))
        over = (long + short - 1) / 2
        return str((long - over) / (short - over)) if short > over else None
    except (KeyError, InvalidOperation):
        return item["longShortRatio"]


def rest_metrics(symbol: str, start_ms: int, end_ms: int, patient: bool = True) -> list[tuple]:
    """market.rest_metrics: the rows with create_time in [start_ms, end_ms) from the public futures/data endpoints
    (the last 30 days only), as market.metrics.rows gives an archive's: (symbol, create_time, open interest, the three
    ratios) as decimal texts, a ratio REST lacks None; a row without open interest is left out, as no archive row
    lacks it. An account ratio is the archive's kind too (archived_ratio), so the export shows REST's own value."""
    sources.check_symbol(symbol)
    found: dict[int, dict[str, str]] = {}
    for name, (endpoint, field) in ENDPOINTS.items():
        cursor, last = start_ms, end_ms - 1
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
                if name in writers.ACCOUNT_RATIOS and item.get(field) not in (None, ""):
                    item[field] = archived_ratio(item)
                created = int(item["timestamp"])
                if start_ms <= created < end_ms and item.get(field) not in (None, ""):
                    found.setdefault(created, {})[name] = str(item[field])
            following = int(page[-1]["timestamp"]) + STEP
            if following <= cursor:
                break
            cursor = following
    return [(symbol, created, exact(values["sum_open_interest"], f"{symbol} sum_open_interest"),
             *(ratio(values[name], f"{symbol} {name}") if name in values else None
               for name in RATIOS))
            for created, values in sorted(found.items()) if "sum_open_interest" in values]


def fetched(cache: Path, symbol: str, days: list[date], first: date | bool, today: date, unpublished: set[tuple[str, date]],
            newest: date | None, log) -> tuple[bool, bool, date | None]:
    """Download the archives of `days`, a month's of a contract due from `first` (False: one holding rows), into the cache outside the import lock, so
    that retries and back-off never hold it; import_month then reads them from the cache. (whether an import may have something to store, whether a day may still come,
    `newest` with these days).
    A day closed longer ago than SETTLE_DAYS with nothing usable is `unpublished`, not asked for again until the process
    restarts, once anyone holds a day as late (`newest`): until then the fault may be the source's or this code's, and the
    day stays missing."""
    usable = [day for day in days if day_rows(cache, symbol, day, log) is not None]
    newest = max([*usable, *([newest] if newest else [])], default=None)
    gone = [day for day in days if day not in usable]
    unpublished.update((symbol, day) for day in passed(gone, today, newest))
    # Asked for from its first day due, the month may need naming it absent (write).
    empty = days[0] in (first, days[0].replace(day=1)) and newest is not None and newest >= days[0]
    return bool(usable) or empty, any((today - day).days <= sources.SETTLE_DAYS for day in gone), newest


def passed(gone: list[date], today: date, newest: date | None) -> list[date]:
    """The days of `gone` (nothing usable) no longer waited for: closed longer ago than SETTLE_DAYS, and no later than the
    `newest` day anyone holds, so the fault is not the source's or this code's. The index klines' too (market.index_klines)."""
    return [day for day in gone if (today - day).days > sources.SETTLE_DAYS and newest is not None and day <= newest]


# What is due (market.follow)

def missing(held: set[date], first: date, today: date, unpublished=()) -> dict[date, list[date]]:
    """The days from `first` before `today` not held and not known to have no archive, by month."""
    found: dict[date, list[date]] = {}
    for count in range((today - first).days):
        day = first + timedelta(days=count)
        if day not in held and day not in unpublished:
            found.setdefault(day.replace(day=1), []).append(day)
    return found


def ended(profile: dict, held: dict[str, date], bars: dict[date, date]) -> set[str]:
    """The contracts of `held` ({contract: the day before the first one it lacks}) that trade no more after it: no metrics
    come (files.followed_metrics). `bars`: {month: its first day not held}. A contract's own stored minutes say so, reaching
    more than SETTLE_DAYS past that day: one the bars lack may trade on."""
    past = {symbol: day + timedelta(days=sources.SETTLE_DAYS + 1) for symbol, day in held.items()}
    if not (past := {symbol: day for symbol, day in past.items() if bars and day < max(bars.values())}):
        return set()
    market = files.open_market(profile, "reader")
    ends = klines.bar_contracts(market, max(bars))
    held = {symbol: held[symbol] for symbol, day in past.items() if ends.get(symbol, 0) > clock.day_ms(day)}
    return set(held) - files.traded_after(market, held)


# The metrics pool's history (market.follow)

SECONDS = 3600  # the longest one round starts a group of contracts for: a round is stuck after health.STALE
GROUP = 50  # contracts a download takes together
WORKERS = 16  # archives downloaded side by side (measured 2026-12-24: about 246 a second, 11 KB each)


def _download(cache: Path, wanted: dict[str, list[date]], log) -> dict[tuple[str, date], bool | Exception]:
    """The archive of each contract's days, in the cache before any import takes the lock: whether it is usable (day_rows), or its
    failure. Nothing more is asked once the source cannot be reached."""
    down: list[Exception] = []

    def fetch(item: tuple[str, date]) -> bool | Exception:
        if down:
            return down[0]
        try:
            return day_rows(cache, *item, log) is not None
        except Exception as exc:
            if getattr(exc, "code", None) == "SOURCE_UNREACHABLE":
                down.append(exc)
            return exc
    items = [(symbol, day) for symbol, days in wanted.items() for day in days]
    with ThreadPoolExecutor(WORKERS) as pool:
        return dict(zip(items, pool.map(fetch, items), strict=True))


def backfill(profile: dict, wanted: dict[date, dict[str, date]], first: date, today: date, cache: Path, unpublished: set[tuple[str, date]],
             skipped: dict[tuple[str, str], list[date]], log, entry: dict, failed: Callable[[Exception], str],
             superseded: Callable[[], bool]) -> None:
    """The metrics from `first` that the contracts due (`wanted`, of `due`) in each stored month but the newest (kept daily) lack,
    newest month first, for SECONDS. `failed(failure)`: "retry" (a later round asks the contract again), "contract" (`skipped` in
    that month until the service restarts) or else the backfill ends. It leaves the rest to a later round (`entry`'s left, contract
    months) too once the round is `superseded` or the source cannot be reached. An `unpublished` day is not asked for again."""
    until, latest = time.monotonic() + SECONDS, max(wanted, default=None)
    entry["left"] = 0
    stored = stored_days(files.open_market(profile, "reader"))
    newest = max((day for months in stored.values() for days in months.values() for day in days), default=None)

    def refused(symbol: str, exc: Exception) -> bool:
        """Leave or skip one contract's month; False when the backfill ends."""
        if (action := failed(exc)) == "retry":
            entry["left"] += 1
        elif action == "contract":
            skipped.setdefault(("metrics_history", symbol), []).append(month)
            log(f"{symbol} {month:%Y-%m}: no metrics: {exc}")
        return action in ("retry", "contract")

    for month in sorted((at for at in wanted if first < clock.next_month(at) and at != latest), reverse=True):
        whole = {symbol: [day for day in clock.month_days(month) if day >= since] for symbol, since in wanted[month].items()}
        lacking: dict[str, list[date]] = {}
        ready: list[str] = []
        asked, ended = 0, False
        others = any(months.get(month) for months in stored.values())
        for symbol in sorted(whole):
            held = stored.get(symbol, {}).get(month, set())
            days = [day for day in whole[symbol] if first <= day < today and day not in held and (symbol, day) not in unpublished]
            if days and month not in skipped.get(("metrics_history", symbol), ()):
                lacking[symbol] = days
        for at in range(0, len(lacking), GROUP):
            group = dict(list(lacking.items())[at:at + GROUP])
            if ended or time.monotonic() >= until or superseded():
                entry["left"] += len(group)
                continue
            asked += len(group)
            found = _download(cache, group, log)
            newest = max([day for (_, day), usable in found.items() if usable is True] + ([newest] if newest else []), default=None)
            for symbol, days in group.items():
                if exc := next((item for day in days if isinstance(item := found[symbol, day], Exception)), None):
                    if getattr(exc, "code", None) == "SOURCE_UNREACHABLE":
                        until = 0.0
                    if not refused(symbol, exc):
                        ended = True
                        break
                    continue
                gone = [day for day in days if not found[symbol, day]]
                given_up = passed(gone, today, newest)
                unpublished.update((symbol, day) for day in given_up)
                entry["left"] += len(gone) > len(given_up)
                if len(gone) < len(days):
                    ready.append(symbol)
        # Once others hold the month: contracts without one usable archive of it, whichever round or step (follow._round_metrics)
        # asked for the last of its days, are stored so (write).
        absent = {symbol for symbol, days in whole.items() if (others or ready) and not ended and days[0] >= first
                  and month not in stored.get(symbol, {}) and month not in skipped.get(("metrics_history", symbol), ())
                  and all((symbol, day) in unpublished for day in days)}

        def left_out(symbol: str, exc: Exception, whole: dict[str, list[date]] = whole, absent: set[str] = absent) -> bool:
            nonlocal ended
            if symbol in absent:
                if getattr(exc, "code", None) == "ARCHIVE_NOT_PUBLISHED":  # nobody holds rows of the month: not imported
                    return True
                unpublished.difference_update((symbol, day) for day in whole[symbol])
            ended = not refused(symbol, exc)
            return not ended
        if names := sorted({*ready, *absent}):
            try:
                entry["rows"] += import_month(profile, month, cache, names, log=lambda line: None, first=first, refused=left_out)["rows"]
            except Exception as exc:  # of the whole call: nothing was written
                for symbol in names:
                    if not left_out(symbol, exc):
                        break
        for symbol in lacking:  # a contract no longer followed is in no listing the cache's eviction reads
            for day in lacking[symbol]:
                sources.forget(cache, sources.metrics_key(symbol, day.isoformat()))
        if ended:
            return
        if asked:
            log(f"metrics history {month:%Y-%m}: {asked} of {len(lacking)} contracts asked for, {entry['rows']} rows this round")
    if entry["left"]:
        log(f"metrics history: {entry['left']} contract months left to a later round")
