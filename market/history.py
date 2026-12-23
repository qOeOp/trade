"""The stored one-minute bars, read a series at a time (`market.bar_runs`, `market.read_series`), and what an export
takes from each contract's whole stored history (`market.contract_history`): the price grid's divisors, the first and
last stored bars and where its stored trades stop and resume (`market.trade_halts`), from one read of each `bar` month
file for every contract at once (a file holds every contract, so each file is one task). The same read keeps each
contract's bars of the export's window apart (`kept_series`), so no bar file is read a second time."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
import contextlib
import json
from math import gcd
import os
from pathlib import Path
from typing import Any
import uuid

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from market import files, lifecycle, schema, series
from market.sources import DAY, MINUTE
from shared.refusals import refuse


COLUMNS = series.COLUMNS


# Reads of the stored minutes

def bar_runs(market: files.Market, market_day: str | None, entry: files.DataFile, symbols: list[str] | None,
             columns: tuple[str, ...] = COLUMNS, start_ms: int | None = None, end_ms: int | None = None
             ) -> Iterator[tuple[str, str, dict[str, np.ndarray]]]:
    """(symbol, price type, {column: values}) of each series of `symbols` (None: every one) in one bar file in
    [start_ms, end_ms) at the market day. The file is in key order, so a series is one run of rows and is finished
    before the next."""
    key: tuple[str, str] | None = None
    pending: list[dict[str, np.ndarray]] = []

    def finish() -> Iterator[tuple[str, str, dict[str, np.ndarray]]]:
        if key is not None:
            yield *key, {name: np.concatenate([part[name] for part in pending]) for name in columns}

    for batch in files.file_batches(files.file_source(market, entry), schema.BAR, symbols, start_ms,
                                    files.visible("bar", market_day, end_ms),
                                    columns=["symbol", "price_type", *columns]):
        names, kinds = (pc.dictionary_encode(batch.column(name)) for name in ("symbol", "price_type"))
        symbol_at, kind_at = names.indices.to_numpy(), kinds.indices.to_numpy()
        values = {name: batch.column(name).to_numpy() for name in columns}
        bounds = [0, *(np.flatnonzero(np.diff(symbol_at) | np.diff(kind_at)) + 1).tolist(), len(symbol_at)]
        for low, high in zip(bounds, bounds[1:], strict=False):
            if low == high:
                continue
            found = (names.dictionary[symbol_at[low]].as_py(), kinds.dictionary[kind_at[low]].as_py())
            if found != key:
                if key is not None and found < key:
                    raise refuse("SERIES_UNSORTED", f"{entry.relative}: {' '.join(found)} rows follow {' '.join(key)} rows",
                                 missing=(entry.relative,))
                yield from finish()
                key, pending = found, []
            pending.append({name: part[low:high] for name, part in values.items()})
    yield from finish()


def read_series(market: files.Market, market_day: str | None, symbol: str, start_ms: int,
                end_ms: int) -> dict[str, dict[str, np.ndarray]]:
    """Both series' one-minute integer bars in [start_ms, end_ms) at an exact market day ({"LAST": ..., "MARK": ...}),
    from one read of each bar file: the files are disjoint in time and each is in key order."""
    parts: dict[str, list[dict[str, np.ndarray]]] = {kind: [] for kind in series.PRICE_TYPES}
    for entry in files.entries(market, "bar", [symbol], start_ms, files.visible("bar", market_day, end_ms)):
        for _, kind, bars in bar_runs(market, market_day, entry, [symbol], COLUMNS, start_ms, end_ms):
            parts[kind].append(bars)
    return {kind: {name: np.concatenate([np.empty(0, np.int64), *(part[name] for part in found)]) for name in COLUMNS}
            for kind, found in parts.items()}


def read_bars(market: files.Market, market_day: str | None, symbol: str, price_type: str, start_ms: int,
              end_ms: int) -> dict[str, np.ndarray]:
    """One series' one-minute integer bars in [start_ms, end_ms) at an exact market day (read_series)."""
    return read_series(market, market_day, symbol, start_ms, end_ms)[price_type]


# market.contract_history

QUIET_DAYS = 7  # a contract counts as halted when it trades no more for this long, up to its next trade or the market day's end


def _gcd(values: np.ndarray) -> int:
    return int(np.gcd.reduce(values, axis=None)) if values.size else 0


def _file_history(job: tuple[files.Market, str, files.DataFile, list[str], int | None, tuple[int, Path] | None,
                             Path | None]) -> dict[str, dict]:
    """What one bar file gives contract_history of each contract of the job it holds: its LAST rows and their prices'
    divisors, each series' first and last minute, and the first and last traded minute (volume above zero) with the
    halts between. With `kept` (end_ms, directory) each series' bars in [start_ms, end_ms) are written under the
    directory for kept_series. With `facts`, a file of the export cache, what the file gave before is taken from it
    and only the contracts it does not name are read (a file the window reaches into is read for its bars anyway);
    of a file's facts only `gcd_start` depends on the window, and outside the window it is the file's `gcd` or 0."""
    market, market_day, entry, symbols, start_ms, kept, facts = job
    held: dict[str, dict | None] = {}
    if facts is not None:
        with contextlib.suppress(OSError, ValueError):
            held = json.loads(facts.read_text(encoding="utf-8"))
    reads = symbols if kept is not None or facts is None else [symbol for symbol in symbols if symbol not in held]
    found: dict[str, dict] = {}
    for symbol, kind, bars in bar_runs(market, market_day, entry, reads,
                                       COLUMNS if start_ms is not None else ("ts_open", "volume")) if reads else ():
        own = found.setdefault(symbol, {"rows": 0, "gcd": 0, "gcd_start": 0, "edges": {}, "traded": None})
        opens = bars["ts_open"]
        own["edges"][kind] = int(opens[0]), int(opens[-1])
        if kept is not None and (inside := (opens >= start_ms) & (opens < kept[0])).any():
            (kept[1] / symbol).mkdir(parents=True, exist_ok=True)
            pq.write_table(pa.table({name: values[inside] for name, values in bars.items()}),
                           kept[1] / symbol / f"{entry.start_ms:020d}-{kind}", compression="zstd", use_dictionary=False,
                           column_encoding=dict.fromkeys(COLUMNS, "DELTA_BINARY_PACKED"))
        if kind != "LAST":
            continue
        own["rows"] = len(opens)
        if start_ms is not None:
            prices = np.column_stack([bars[name] for name in COLUMNS[1:5]])
            own["gcd"], own["gcd_start"] = _gcd(prices), _gcd(prices[opens >= start_ms])
        traded = opens[bars["volume"] > 0]
        if len(traded):
            wide = np.flatnonzero(np.diff(traded) - MINUTE >= QUIET_DAYS * DAY)
            own["traded"] = (int(traded[0]), int(traded[-1]),
                             [(int(traded[i]) + MINUTE, int(traded[i + 1])) for i in wide])
    if facts is None:
        return found
    for symbol in symbols:
        if symbol not in reads and (piece := held[symbol]) is not None:
            first, latest, spans = piece["traded"] or (None, None, [])
            found[symbol] = {**piece, "gcd_start": piece["gcd"] if start_ms is not None and entry.start_ms >= start_ms else 0,
                             "edges": {kind: tuple(edge) for kind, edge in piece["edges"].items()},
                             "traded": piece["traded"] and (first, latest, [tuple(span) for span in spans])}
    if reads:
        held.update({symbol: found[symbol] | {"gcd_start": None} if symbol in found else None for symbol in reads})
        facts.parent.mkdir(parents=True, exist_ok=True)
        beside = facts.with_name(f"{facts.name}.{uuid.uuid4().hex}")
        beside.write_text(json.dumps(held), encoding="utf-8")
        os.replace(beside, facts)  # two exports at once: the later one's contracts stay, the other's are read again
    return found


def kept_series(directory: Path, symbol: str) -> dict[str, dict[str, np.ndarray]]:
    """read_series of `symbol` over the window contract_history kept under `directory`: the same bars, from the
    files that one read of each bar file wrote, in the bar files' order."""
    parts = sorted((directory / symbol).glob("*")) if (directory / symbol).is_dir() else []
    found = {kind: [pq.read_table(path) for path in parts if path.name.endswith(f"-{kind}")]
             for kind in series.PRICE_TYPES}
    return {kind: {name: np.concatenate([np.empty(0, np.int64), *(part.column(name).to_numpy() for part in tables)])
                   for name in COLUMNS} for kind, tables in found.items()}


def contract_history(market: files.Market, market_day: str, symbols: list[str], start_ms: int | None,
                     pool: ProcessPoolExecutor | None = None, kept: tuple[int, Path] | None = None,
                     facts: Path | None = None) -> dict[str, dict]:
    """market.contract_history: per contract of `symbols` what the export takes from its whole stored LAST history at
    the market day: `rows`, the greatest common divisors `gcd` of every price and `gcd_start` of those opening at or
    after `start_ms` (price_grid; both 0 with `start_ms` None, which reads no price), the first and last stored open
    time of its LAST and MARK bars (`edges`, coverage_facts) and its `halts` (trade_halts). Each bar file is read once
    for every contract, by `pool` when given; with `kept` (end_ms, a new directory) that read also keeps each
    contract's bars of [start_ms, end_ms) under the directory (kept_series). With `facts`, a directory of the export
    cache at this market day, what each file gave is kept there by the file's size and time, and an export of another
    window reads only the files its window reaches into."""
    names, end_ms = sorted(symbols), files.day_end("bar", market_day)
    jobs = []
    for entry in files.entries(market, "bar", None, 0, end_ms):
        window = fact = None
        if start_ms is not None:
            window = kept if kept is not None and start_ms < entry.end_ms and entry.start_ms < kept[0] else None
            # A file the start falls inside gives a gcd_start of its own: it is kept only when read for its bars too.
            if facts is not None and (window is not None or not entry.start_ms < start_ms < entry.end_ms):
                stat = (market.root / entry.relative).stat()
                fact = facts / f"{entry.start_ms:020d}-{stat.st_size}-{stat.st_mtime_ns}.json"
        jobs.append((market, market_day, entry, names, start_ms, window, fact))
    found: dict[str, dict[str, Any]] = {
        symbol: {"rows": 0, "gcd": 0, "gcd_start": 0, "edges": {"LAST": (None, None), "MARK": (None, None)},
                 "halts": []} for symbol in names}
    last: dict[str, int] = {}  # each contract's last traded minute so far
    for part in pool.map(_file_history, jobs) if pool is not None else map(_file_history, jobs):  # in time order
        for symbol, piece in part.items():
            into = found[symbol]
            into["rows"] += piece["rows"]
            into["gcd"], into["gcd_start"] = gcd(into["gcd"], piece["gcd"]), gcd(into["gcd_start"], piece["gcd_start"])
            for kind, (low, high) in piece["edges"].items():
                first = into["edges"][kind][0]
                into["edges"][kind] = (low if first is None else first, high)
            if piece["traded"] is not None:
                first, latest, inside = piece["traded"]
                if symbol in last and first - last[symbol] - MINUTE >= QUIET_DAYS * DAY:
                    into["halts"].append((last[symbol] + MINUTE, first))
                into["halts"] += inside
                last[symbol] = latest
    for symbol, latest in last.items():
        if end_ms - latest - MINUTE >= QUIET_DAYS * DAY:
            found[symbol]["halts"].append((latest + MINUTE, None))
    return found


def trade_halts(market: files.Market, market_day: str, symbols: list[str],
                pool: ProcessPoolExecutor | None = None) -> dict[str, list[tuple[int, int | None]]]:
    """market.trade_halts: {symbol: [(stop, resumption or None)] in ms} of the LAST trades stored through `market_day`:
    each span of at least QUIET_DAYS between two consecutive traded minutes, from the first's close to the second's
    open, and after the last traded minute up to the market day's end (resumption None). Missing minutes count like
    minutes without volume: no position is carried over a span without data either."""
    return {symbol: found["halts"] for symbol, found in
            contract_history(market, market_day, symbols, None, pool).items() if found["halts"]}


def piece_cuts(episodes: list[dict] | None) -> list[tuple[int, int | None]]:
    """The (low_ms, high_ms) of each piece's kline history: the whole history without a lifecycle, else each
    episode's complete minutes (split_episodes)."""
    if not episodes:
        return [(0, None)]
    return [(-(-episode["start_ns"] // 1_000_000), ended // 1_000_000 if (ended := lifecycle.termination(episode))
             is not None else None) for episode in episodes]
