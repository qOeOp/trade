"""The month import of complete aggTrades (`import_month`, market import-trades): each ended contract month one
agg_trade file (market.aggtrades reads the archives), written in a worker process each while the import lock is held,
and a day whose ids break filled from its raw trades archive when market.gapfill accepts the fill (`filled_month`):
the month is then written accepting exactly those breaks, and the fill rows go to agg_trade_fill, placed before the
month's agg_trade file.
"""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path
import time

import numpy as np

from market import aggtrades, files, gapfill, history, importers, sources
from market.sources import DAY
from shared import clock, pools
from shared.errors import Refusal
from shared.refusals import refuse

# What one worker holds at its peak: it streams a day's batches into one row group, so a larger month holds no more.
# Measured in a container (peak resident size, #6183): 0.44 GiB for 20.5 million rows (BTCUSDT 2020-03), 0.48 GiB
# for 53.5 million (ETHUSDT 2024-03).
WORKER_MEMORY = 2**29


def untraded(market: files.Market, symbol: str, month: date) -> frozenset[str]:
    """The days (YYYY-MM-DD) of a `month` the bars hold whole before the contract's first traded minute there and after its
    last, and the eve of the month when it did not trade then: it was not listed, and Binance publishes no aggTrades archive of
    them. Its own minutes without volume say so of a day; without any, that it traded at no time in the month next to them,
    whose bars are held whole too: else its bars have a gap, and it may have traded. None when they hold no trade of it in the month."""
    before, after = (month - timedelta(days=1)).replace(day=1), clock.next_month(month)
    bars = history.read_bars(market, None, symbol, "LAST", clock.day_ms(before), clock.day_ms(clock.next_month(after)))
    days = bars["ts_open"] // DAY
    held, traded = (set(map(int, np.unique(found))) for found in (days, days[bars["volume"] > 0]))
    low, high = clock.day_ms(month) // DAY, clock.day_ms(after) // DAY
    whole = [clock.ms_day(entry.start_ms) for entry in files.entries(market, "bar", None, clock.day_ms(before), clock.day_ms(after) + 1)
             if (files.last_time(market, entry) or 0) >= entry.end_ms - DAY]
    if month not in whole or not (own := {day for day in traded if low <= day < high}):
        return frozenset()
    new, over = before in whole and min(traded) >= low, after in whole and max(traded) < high
    return frozenset(clock.ms_day(day * DAY).isoformat() for day in range(low - 1, high)
                     if day < min(own) and day not in traded and (day in held or new) or day > max(own) and (day in held or over))


def import_month(profile: dict, month: date, cache: Path, symbols: list[str], log=print) -> dict:
    """One ended month of each contract in `symbols`, each its own file (importers.import_contracts). The contracts are
    written several at once, each in a worker process (parsing a day's CSV is the work): as many as this process has
    CPUs and its container's memory holds at WORKER_MEMORY each (shared.pools.room), while this process holds the
    import lock and places their files in contract order. A contract's refusal leaves the other contracts' files in
    place; the refusal raised is that of the first refused contract, and its message names the others written."""
    def run(market: files.Market, scope: list[str], start: int, end: int) -> dict:
        jobs = [{"root": str(market.root), "symbol": symbol, "cache": str(cache), "start": start, "end": end,
                 "held": bool(files.entries(market, "agg_trade", [symbol], start, end)),
                 "earlier": importers.earlier_file(market, "agg_trade", symbol, start),
                 "untraded": untraded(market, symbol, month)} for symbol in scope]
        with pools.room(WORKER_MEMORY, min(len(jobs), os.process_cpu_count() or 1), "the trades import") as workers:
            return {"codec": aggtrades.CODEC,
                    "per_symbol": importers.contract_files(market, jobs, trade_month, workers, log)}
    # an empty, repeated or malformed list is EMPTY_SYMBOLS
    return importers.import_contracts(profile, month, symbols or [], importers.closed_month, run,
                                  "the market holds no bars yet")


def filled_month(cache: Path, symbol: str, start: int, end: int, earlier: bool, consume, untraded: frozenset[str]):
    """`consume(month_rows(...))` and the fills it took, {day: gapfill.Fill}: at a day whose ids break
    (SEQUENCE_GAP), that day's fill (market.gapfill.day_fill, which refuses SEQUENCE_GAP naming the check that failed)
    and the month read again accepting exactly its breaks, once per such day."""
    fills: dict = {}
    while True:
        try:
            return consume(aggtrades.month_rows(cache, symbol, start, end, earlier, fills, untraded)), fills
        except Refusal as exc:
            day = refused_day(exc)
            if exc.code != "SEQUENCE_GAP" or day is None or day in fills:
                raise
            fills[day] = gapfill.day_fill(cache, symbol, day)


def refused_day(exc: Refusal) -> str | None:
    """The day (YYYY-MM-DD) a refusal of one archive day names ("SYMBOL YYYY-MM-DD"), None for any other."""
    try:
        return date.fromisoformat((exc.missing or ("",))[0].split()[-1]).isoformat()
    except (ValueError, IndexError):
        return None


def trade_month(job: dict) -> dict:
    """One contract month as one file (in a worker process): {written, first, result}, `first` the month's fill file
    (written when a day was filled, or to empty one an earlier crash left without its agg_trade file), placed
    before it."""
    started = time.monotonic()
    symbol, cache, start, end = job["symbol"], Path(job["cache"]), job["start"], job["end"]
    if job["held"]:  # this contract only: the others of the call go on
        raise refuse("MONTH_EXISTS", f"the market already holds {clock.ms_day(start):%Y-%m} aggTrades of {symbol}",
                     missing=(f"{clock.ms_day(start):%Y-%m}",))
    market, month = importers.worker_market(job), clock.ms_day(start)
    total = 0

    def write(found):
        nonlocal total
        total = 0

        def rows():
            nonlocal total
            for batch in found:
                total += batch.num_rows
                yield batch
        return files.write_file(market, "agg_trade", month, symbol, rows())

    written, fills = filled_month(cache, symbol, start, end, job["earlier"], write, job["untraded"])
    kept = {day: fill for day, fill in fills.items() if start <= clock.day_ms(date.fromisoformat(day)) < end}
    first = []
    if kept or (market.root / files.relative_path("agg_trade_fill", month, symbol)).exists():
        first.append(files.write_file(market, "agg_trade_fill", month, symbol,
                                      [gapfill.fill_batch(symbol, kept[day]) for day in sorted(kept)]))
    result: dict = {"rows": total, "seconds": round(time.monotonic() - started, 1)}
    if kept:
        result["filled"] = {day: fill.readings for day, fill in sorted(kept.items())}
    return {"written": written, "first": first, "result": result}


def sound(profile: dict, cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """A cached month read through outside the import lock as the import reads it (filled_month, a break
    filled from the raw trades archive when it can be): False at a broken aggTrade sequence no fill mends or any
    other refusal of an archive's content, so a hole whose gap is still there never takes the lock to write the days
    before the gap and roll them back."""
    def drain(rows) -> None:
        for _ in rows:
            pass
    try:
        filled_month(cache, symbol, clock.day_ms(month), clock.day_ms(clock.next_month(month)), earlier,
                     drain, untraded(files.open_market(profile, "reader"), symbol, month))
    except Refusal:
        return False
    return True


# A month's archives in the cache, outside the import lock (market.follow)

def archive_keys(symbol: str, month: date, eve: bool = True) -> list[str]:
    """The daily archives an import of `month` reads: the eve (the carried state), with `eve`, and every day."""
    days = ([month - timedelta(days=1)] if eve else []) + clock.month_days(month)
    return [sources.aggtrades_key(symbol, day.isoformat()) for day in days]


def published(profile: dict, cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """Download a month's aggTrades archives into the cache, streamed and outside the import lock, with the eve's when
    the contract holds an `earlier` month (the import requires it then, aggtrades.month_rows). Whether all are out but
    those of days before its listing or after its delisting (untraded)."""
    idle = None
    for key in archive_keys(symbol, month, earlier):
        if sources.published(cache, key) is None:
            if idle is None:  # reads the month's bars: only for a contract that lacks one
                idle = untraded(files.open_market(profile, "reader"), symbol, month)
            if sources.period(key) not in idle:
                return False
    return True


def clear(cache: Path, symbol: str, month: date) -> None:
    for key in archive_keys(symbol, month):
        sources.forget(cache, key)


def republished(cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """Whether a hole month is worth importing again: one of its archives was never cached here, or Binance has
    published another checksum for one of them since (the stale copy is dropped). One small request a day."""
    changed = False
    for key in archive_keys(symbol, month, earlier):
        # Every key is asked: an archive not cached must not leave a later one's republished copy stale.
        changed = sources.republished(cache, key) is not False or changed
    return changed
