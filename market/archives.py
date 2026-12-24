"""The archive cache of `market follow`: each downloaded archive whose data the market holds and no later import reads
is dropped (`evict`), judged by a round's listing of what the market holds (market.follow._listings)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from market import sources
from shared import clock


def _bars_done(through: dict[date, date], month: date) -> bool:
    """The bars hold `month` through its end and the month after has begun: no import or wait reads its archives."""
    after = clock.next_month(month)
    return through.get(month) == after and after in through


def _spent(kind: str, symbol: str, day: str, listing: dict, interval: str = "1m") -> bool:
    """Whether the stored market already holds what an archive of `kind` for `day` (YYYY-MM or YYYY-MM-DD) gives, so
    that no later import reads it: a metrics day held; an aggTrades day (or a raw trades day, which fills one) of a
    held month, the last one only once the month after is held too (its import reads it as the eve), so a hole's
    archives and its eve stay for its retry; a
    bars archive of a month the bars hold through its end once the month after has begun, of a longer kline interval
    only once the contract's file holds its klines (#5126)."""
    month = date.fromisoformat(day[:7] + "-01")
    if kind == "metrics":
        return len(day) == 10 and date.fromisoformat(day) in listing["metrics_days"](symbol, month)
    if kind in ("aggTrades", "trades"):
        held = listing["trades"].get(symbol, set())
        last = len(day) == 10 and date.fromisoformat(day) == clock.next_month(month) - timedelta(days=1)
        return month in held and (not last or clock.next_month(month) in held)
    return _bars_done(listing["bars"], month) and (interval == "1m" or interval in listing["klines"](month).get(symbol, ()))


def evict(cache: Path, listing: dict) -> int:
    """Drop from the cache each archive (and its .CHECKSUM) whose data the market holds and no later import reads
    (`_spent`); the bytes freed. A month imported again (a re-download, a hole filled) downloads them again."""
    freed = 0
    root = Path(cache) / sources.UM
    for kind, frequency in (("aggTrades", "daily"), ("trades", "daily"), ("metrics", "daily"),
                            *((kind, frequency) for kind in sources.KINDS for frequency in ("monthly", "daily"))):
        folder = root / frequency / kind
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            name = path.name.removesuffix(".CHECKSUM")
            if not name.endswith(".zip") or not path.is_file():
                continue
            try:
                symbol, *interval = path.relative_to(folder).parts[:-1]
                spent = _spent(kind, symbol, sources.period(path.parent.as_posix() + "/" + name), listing, *interval)
            except ValueError:  # not an archive name this cache writes
                continue
            if spent:
                freed += path.stat().st_size
                path.unlink(missing_ok=True)
    return freed
