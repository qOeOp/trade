"""The closes of Binance's 5-minute index klines (engine.index_klines.SERIES, a table each; docs/plans/premium-index-20261224.zh.md),
stored exactly and kept by market.follow for every contract month the klines hold.

Each contract's month is one row group of the month's file, written once a round for all of them. Its days come from the monthly archive, then the daily ones, then, a day later, public
REST: monthly archives leave whole days out. A row Binance took no sample for (count 0: an outage, a suspension, after a
delisting) repeats the last value and is dropped, as is one with a number that is none; nothing is filled in. A contract
the file names in files.NONE is one no source has anything of in the month, though they have for others; one it does not hold is not imported.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import io
from pathlib import Path
import time
import zipfile

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

from engine.index_klines import INTERVAL, SCALE, SERIES, Series
from market import files, metrics, schema, sources, store
from shared import clock
from shared.errors import Refusal


SECONDS = 3600  # the longest one call starts groups of contracts for
GROUP = 50  # contracts a download takes together
WORKERS = 16
FEW = 3  # days asked for one by one rather than by the month's archive
READ = ("open_time", "close", "count")
Rows = tuple[np.ndarray, np.ndarray]  # opens, closes


def sound(table: pa.Table, low: int, high: int, label: str, signed: bool = True) -> tuple[Rows, set[date], int]:
    """(the usable rows of a source's texts (READ) that open in [low, high), in order; the days it gives any row of, sampled
    or not; the rows dropped for what they say). An open given two closes has none; a close not
    above 0 is no close unless `signed`."""
    good = pc.and_(pc.match_substring_regex(table["open_time"], r"^\d{1,18}$"), pc.and_(
        pc.match_substring_regex(table["close"], r"^-?\d{1,10}(\.\d{1,8}0*)?$"),
        pc.match_substring_regex(table["count"], r"^\d{1,18}$")))
    kept = table.filter(good)
    opens, counts = (pc.cast(kept[name], pa.int64()).to_numpy() for name in ("open_time", "count"))
    inside = (opens >= low) & (opens < high) & (opens % sources.STEP_MS[INTERVAL] == 0)
    days = {clock.ms_day(int(day) * sources.DAY) for day in np.unique(opens[inside] // sources.DAY)}
    sampled = inside & (counts > 0)
    closes = store.scaled(kept["close"].filter(pa.array(sampled)), SCALE, label)[0]
    priced = np.full(len(closes), True) if signed else closes > 0
    unpriced = len(closes) - int(priced.sum())
    pairs = np.unique(np.column_stack([opens[sampled][priced], closes[priced]]), axis=0)  # by open; identical repeats once
    moments, times = np.unique(pairs[:, 0], return_counts=True)
    pairs = pairs[np.isin(pairs[:, 0], moments[times == 1])]
    return (pairs[:, 0], pairs[:, 1]), days, table.num_rows - int(inside.sum()) + int((times > 1).sum()) + unpriced


def _archive(path: Path) -> pa.Table:
    """An archive's READ columns as texts; those before 2022 have no header."""
    raw = sources.csv_bytes(path)
    return pcsv.read_csv(
        io.BytesIO(raw), pcsv.ReadOptions(column_names=None if raw.startswith(b"open_time") else list(sources.KLINE_COLUMNS)),
        pcsv.ParseOptions(invalid_row_handler=lambda row: "skip"),
        pcsv.ConvertOptions(include_columns=list(READ), column_types=dict.fromkeys(READ, pa.string()))).select(list(READ))


def _rest(series: Series, symbol: str, low: int, high: int, patient: bool = True) -> pa.Table:
    """What public REST gives of the klines that open in [low, high), as _archive gives an archive."""
    rows = sources.rest_index_klines(series.path, series.parameter, symbol, INTERVAL, low, high, patient)
    return pa.table({name: pa.array([row[at] for row in rows], pa.string()) for at, name in enumerate(READ)})


def rest_rows(table: str, symbol: str, low: int, high: int) -> Rows:
    """The rows public REST gives that open in [low, high), asked for from `low` on and not by the day: a day and a few
    minutes lacking are one request. The first refusal by Binance's limits is raised, not waited out."""
    if low >= high:
        return np.empty(0, np.int64), np.empty(0, np.int64)
    return sound(_rest(SERIES[table], symbol, low, high, patient=False), low, high, f"{symbol} {table}", SERIES[table].signed)[0]


def rows_of(table: str, symbol: str, rows: Rows) -> pa.Table:
    """The stored rows of one contract."""
    return pa.table([pa.array([symbol] * len(rows[0]), pa.string()), pa.array(rows[0]), pa.array(rows[1])],
                    schema=schema.TABLES[table].schema)


def gather(table: str, cache: Path, symbol: str, month: date, days: list[date], today: date, log) -> tuple[Rows, set[date]]:
    """(the rows the sources give of `days`, the days none gives any row of). REST is asked for a day only once its archive is
    a day late, so that a day normally comes from its archive. An archive that is not its checksum's or no such CSV counts
    as absent. The cache keeps nothing: the rows are written next, or asked for again."""
    series, left, found = SERIES[table], set(days), []

    def take(rows: pa.Table, low: date, high: date, source: str) -> None:
        nonlocal left
        (opens, closes), given, dropped = sound(rows, clock.day_ms(low), clock.day_ms(high), f"{symbol} {table}", series.signed)
        if dropped:
            log(f"{symbol} {source}: {dropped} unusable {table} rows")
        fresh = np.isin(opens // sources.DAY, [clock.day_ms(day) // sources.DAY for day in left & given])
        found.append((opens[fresh], closes[fresh]))
        left -= given

    def archive(frequency: str, low: date, high: date) -> None:
        key = sources.kline_key(frequency, series.path, symbol, INTERVAL, f"{low:%Y-%m}" if frequency == "monthly" else low.isoformat())
        try:
            if (path := sources.published(cache, key)) is not None:
                take(_archive(path), low, high, key.rsplit("/", 1)[1])
        except (Refusal, pa.ArrowInvalid, KeyError, zipfile.BadZipFile) as exc:
            if isinstance(exc, Refusal) and exc.code not in ("SOURCE_SHAPE", "CHECKSUM_MISMATCH"):
                raise
            log(f"{key}: unusable: {exc}")
        finally:
            sources.forget(cache, key)

    after = clock.next_month(month)
    if len(left) > FEW and after <= today:
        archive("monthly", month, after)
    for day in sorted(left):
        archive("daily", day, day + timedelta(days=1))
    for day in sorted(day for day in left if (today - day).days > 1):
        take(_rest(series, symbol, clock.day_ms(day), clock.day_ms(day) + sources.DAY), day, day + timedelta(days=1), "REST")
    opens, closes = (np.concatenate([np.empty(0, np.int64), *(part[at] for part in found)]) for at in (0, 1))
    order = np.argsort(opens)
    return (opens[order], closes[order]), left


def _write(profile: dict, table: str, month: date, gathered: dict[str, Rows], refused: Callable[[str, Exception], None]) -> int:
    """Add each contract's rows of the days the month's file lacks of it, all in one write; the rows added. One without any
    is named absent there, unless the file has it."""
    market, added, rows = files.open_market(profile, "import"), 0, {}
    with files.lock(market):
        known = {entry.symbol for entry in files.entries(market, table, list(gathered), clock.day_ms(month), clock.day_ms(clock.next_month(month)))}
        for symbol, stored in files.month_rows(market, table, month, gathered).items():
            opens, closes = gathered[symbol]
            held = np.unique(stored["ts_open"].to_numpy() // sources.DAY)
            fresh = ~np.isin(opens // sources.DAY, held)  # another import's days stay as it wrote them
            try:
                new = files.contract_rows(table, month, symbol, rows_of(table, symbol, (opens[fresh], closes[fresh])).to_batches())
            except Refusal as exc:
                refused(symbol, exc)
                continue
            if new.num_rows or symbol not in known:
                rows[symbol] = pa.concat_tables([stored, new]).sort_by("ts_open").combine_chunks()
                added += new.num_rows
        if rows:
            files.place(market, [files.write_contracts(market, table, month, rows)])
    return added


def due(profile: dict, members: dict[date, list[str]], today: date, newest: bool) -> dict[date, list[str]]:
    """The contracts of each begun month: its `members` and every contract holding klines then, as a replay trades a contract
    from its listing, before it is a member, to its end. The months that end within the days still waited for (`newest`), which
    hold the newest market day back, oldest first, or those before them, newest first."""
    wanted = {month: set(names) for month, names in members.items()}
    for entry in files.entries(files.open_market(profile, "reader"), "kline"):
        wanted.setdefault(clock.ms_day(entry.start_ms), set()).add(str(entry.symbol))
    since = today - timedelta(days=sources.SETTLE_DAYS + 1)
    return {month: sorted(names) for month, names in sorted(wanted.items(), reverse=not newest)
            if month < today and (clock.next_month(month) > since) == newest}


def keep(profile: dict, table: str, members: dict[date, list[str]], today: date, cache: Path, absent: set[tuple[str, str, date]],
         skipped: dict[tuple[str, str], list[date]], log, entry: dict, failed: Callable[[Exception], str],
         superseded: Callable[[], bool], seconds: float | None = None) -> None:
    """The closed days the `members` of each month lack, the months in the order given, for `seconds` (default SECONDS; 0
    asks for nothing and counts what is left). `failed(failure)`: "retry" (a later
    round asks the contract again), "contract" (`skipped` in that month until the service restarts) or else this ends.
    `entry`'s left counts the contract months a later round goes on with, all of them once the round is `superseded` or the
    source cannot be reached.

    A run of days no source gives keeps the days after it, a later month's too, out for SETTLE_DAYS from its first, so that no
    market day through them reads a hole that fills in later, unless the contract's stored bars show it had stopped trading.
    Then they are stored, and a day of the run still younger than that fills in if it comes: the one late day a named market
    day can gain. A day older than that is `absent` once others hold rows of the month and anyone a day as late
    (metrics.passed), or once its stored bars show it had stopped trading: not asked for again until the service restarts."""
    until = time.monotonic() + (SECONDS if seconds is None else seconds)
    entry.setdefault("left", 0)
    if not members:
        return
    reader = files.open_market(profile, "reader")
    bars = files.last_day(reader, "bar")
    stored = metrics.stored_days(reader, None, min(members, default=None), None, table)
    ended = False
    down: list[Exception] = []  # the source cannot be reached: nothing more is asked of it
    behind: dict[str, date] = {}  # the month a contract still has a day to come of
    nothing: dict[str, set[date]] = {}  # of the month at hand: each contract asked for, and its days without a usable row

    def refused(symbol: str, exc: Exception) -> None:
        nonlocal ended
        nothing.pop(symbol, None)
        if (action := failed(exc)) == "retry":
            entry["left"] += 1
            behind[symbol] = month
        elif action == "contract":
            skipped.setdefault((table, symbol), []).append(month)
            log(f"{symbol} {month:%Y-%m}: no {table}: {exc}")
        else:
            ended = True

    missing = set(absent)

    def holds(symbol: str, day: date) -> bool:
        """Whether the run of missing days `day` is in began within SETTLE_DAYS."""
        while (table, symbol, day - timedelta(days=1)) in missing:
            day -= timedelta(days=1)
        return (today - day).days <= sources.SETTLE_DAYS

    with ThreadPoolExecutor(WORKERS) as pool:  # one, for its threads' kept-alive connections
        for month in members:
            whole = [day for day in clock.month_days(month) if day < today]
            due = {symbol: days for symbol in sorted(members[month]) if month not in skipped.get((table, symbol), ()) and (
                days := [day for day in whole if day not in stored.get(symbol, {}).get(month, ()) and (table, symbol, day) not in absent])}
            for symbol in [symbol for symbol in due if behind.get(symbol, month) < month]:
                del due[symbol]
                entry["left"] += 1
            others = any(months.get(month) for months in stored.values())
            nothing, asked, gathered = {}, 0, {}
            waiting: set[str] = set()  # counted in `left` already
            for at in range(0, len(due), GROUP):
                group = dict(list(due.items())[at:at + GROUP])
                if ended or down or time.monotonic() >= until or superseded():
                    entry["left"] += len(group)
                    continue
                asked += len(group)

                def fetch(item: tuple[str, list[date]], month: date = month) -> tuple[Rows, set[date]] | Exception:
                    if down:
                        return down[0]
                    try:
                        return gather(table, cache, item[0], month, item[1], today, log)
                    except Exception as exc:
                        if getattr(exc, "code", None) == "SOURCE_UNREACHABLE":
                            down.append(exc)
                        return exc
                results = dict(zip(group, pool.map(fetch, group.items()), strict=True))
                missing.update((table, symbol, day) for symbol, result in results.items() if not isinstance(result, Exception) for day in result[1])
                recent = {symbol: days for symbol, result in results.items() if not isinstance(result, Exception) and (
                    days := sorted(day for day in result[1] if (today - day).days <= sources.SETTLE_DAYS))}
                traded = files.traded_after(reader, {symbol: days[0] - timedelta(days=1) for symbol, days in recent.items()})
                for symbol, result in results.items():
                    if isinstance(result, Exception):
                        refused(symbol, result)
                        continue
                    opens, closes = result[0]
                    waits = symbol in recent and (symbol in traded or bars is None or bars < recent[symbol][-1])
                    if waits:
                        entry["left"] += 1
                        waiting.add(symbol)
                        if (first := next((day for day in recent[symbol] if holds(symbol, day)), None)) is not None:
                            behind[symbol] = month
                            early = opens < clock.day_ms(first)
                            opens, closes = opens[early], closes[early]
                    held = {clock.ms_day(int(day) * sources.DAY) for day in np.unique(opens // sources.DAY)}
                    nothing[symbol] = {day for day in group[symbol] if day not in held and not (waits and day >= recent[symbol][0])}
                    if len(opens):
                        gathered[symbol] = (opens, closes)
            others = others or bool(gathered)
            empty = (np.empty(0, np.int64), np.empty(0, np.int64))
            if others and not ended:
                gathered = {**{symbol: empty for symbol in nothing if month not in stored.get(symbol, {})}, **gathered}
            try:
                entry["rows"] += _write(profile, table, month, gathered, refused) if gathered else 0
            except Exception as exc:
                for symbol in gathered:
                    refused(symbol, exc)
            if ended:
                return
            if not nothing:
                continue
            newest = max((day for months in stored.values() for days in months.values() for day in days), default=date.min)
            newest = max([newest, *(clock.ms_day(int(opens[-1])) for opens, _ in gathered.values() if len(opens))])
            # Older ones with no sign that the source works; a recent one in `nothing` waits no more already.
            unsure = {symbol: {day for day in lacked if (today - day).days > sources.SETTLE_DAYS}.difference(
                metrics.passed(sorted(lacked), today, newest)) for symbol, lacked in nothing.items()}
            traded = files.traded_after(reader, {symbol: min(old) - timedelta(days=1) for symbol, old in unsure.items() if old})
            for symbol, lacked in nothing.items():
                again = unsure[symbol]
                if not others:
                    again = lacked
                elif again and bars is not None and bars >= max(again) and symbol not in traded:
                    again = set()  # its bars show it had stopped trading
                absent.update((table, symbol, day) for day in lacked - again)
                entry["left"] += symbol not in waiting and bool(again)
            if not others:
                continue
            log(f"{table} {month:%Y-%m}: {asked} of {len(due)} contracts asked for, {entry['rows']} rows this round")
