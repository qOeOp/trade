"""Export one market day as Nautilus ParquetDataCatalogs for a replay window (`market.export_catalogs`,
`market.export_episode`).

Per contract, `<root>/<SYMBOL>/` holds its receipt `export.json` and one Catalog per piece: the whole
contract when no lifecycle is given (the Catalog sits in the contract directory), one
`episode-<n>/` per lifecycle episode otherwise (a reused ticker becomes independent native
contracts). A Catalog holds the instrument, the stored one-minute LAST bars and one MARK price update
per one-minute MARK bar of the window, one QuoteTick per best bid/ask state inferred from the stored aggTrades
(market.quotes; both sizes the instrument's max quantity: no depth is modeled; none when the terms have no max
quantity or no aggTrades are stored), funding updates at their settlement times, Binance's own LAST klines of every interval held, closed by
the window's end, from the piece's start (the declared histories; market.klines) and the episode's window events. `export.json`, written last, marks a complete export; a cache entry is
keyed by market day, window, lifecycle evidence and the path, size and modification time of the market files read (a
month filled in later changes what a market day holds), and a missing or partial one is exported again. The
receipt keeps the funding settlements' count and bounds, not their times: those stay in the pinned
market day (`market.read_funding`, `market bars`), and the receipt is sealed with every trial.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import errno
import functools
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
import uuid

import numpy as np

from engine import index_klines
from engine.config import EXECUTION_BAR_MINUTES
from market import coverage, files, history, instrument, kline_flow, klines, lifecycle, quotes, schema, series, universe, writers
from market.sources import DAY, MINUTE
from market.tracks import TICKS, TRACKS
from shared import clock, leftovers, pools
from shared.refusals import refuse


TIMEFRAME = f"{EXECUTION_BAR_MINUTES}m"  # the replay's execution bars
WORK = ".export-work-"  # how an export's work directory starts, which a killed exporter leaves (mcp_service.sweep)
FORMAT = coverage.FORMAT
COLUMNS = series.COLUMNS


# Market reads an export writes into a Catalog

def require_funding_files(market: files.Market, symbol: str, opens: np.ndarray) -> None:
    """Every month holding one of the window's LAST bars has its funding file: without it Nautilus would replay that
    month without a single settlement and no check would see it (FUNDING_FILE_MISSING)."""
    months = sorted({clock.ms_day(int(day) * DAY).replace(day=1) for day in np.unique(np.asarray(opens) // DAY)})
    held = {entry.relative for entry in files.entries(market, "funding")}
    absent = [files.relative_path("funding", month) for month in months
              if files.relative_path("funding", month) not in held]
    if absent:
        raise refuse("FUNDING_FILE_MISSING",
                     f"{symbol}: the market holds bars but no funding file in {', '.join(absent)}",
                     missing=tuple(absent))


def quote_rows(market: files.Market, market_day: str, symbol: str, tick: str, low_ms: int, high_ms: int | None,
               end_ms: int):
    """The quote states of [low_ms, min(high_ms, end_ms)) at `market_day` the stored aggTrades give under the terms'
    increment `tick` (market.quotes.states), as (ts, bid, ask) batches; a month without aggTrades exports none."""
    yield from quotes.states(market, market_day, symbol, Decimal(tick), low_ms, end_ms if high_ms is None else min(end_ms, high_ms))


def trade_rows(market: files.Market, market_day: str, symbol: str, low_ms: int, high_ms: int | None, end_ms: int):
    """The stored aggregate trades of [low_ms, min(high_ms, end_ms)) at `market_day` (quotes.trade_rows: a day's fill
    rows in their trade-id place). A month without an agg_trade file exports no trade; the runner refuses the months
    (TRADES_MISSING)."""
    yield from quotes.trade_rows(market, market_day, symbol, low_ms, end_ms if high_ms is None else min(end_ms, high_ms))


def metrics_rows(market: files.Market, market_day: str, symbol: str, low_ms: int, high_ms: int | None,
                 end_ms: int) -> list[tuple]:
    """The stored metrics rows of [low_ms, min(high_ms, end_ms)) at `market_day`: create_time at or after low_ms
    and its visibility (create_time + 10 min) before the end, so a strategy is never handed a row stamped before its input
    starts. A row with an open interest of 0 is left out: REST gives none there, so Paper and Live see none (the archives hold such
    rows beside sound ones, 299 of BTCUSDT in 2024-07). Each as (create_time, sum_open_interest, three ratios or None), in time order. A month not imported exports none; the runner refuses
    it (METRICS_MISSING), but none of metrics_months or that engine.warmup.metrics_due leaves out."""
    stop = end_ms if high_ms is None else min(end_ms, high_ms)
    return [row for batch in files.read_table(market, market_day, "metrics", [symbol], low_ms,
                                                 stop - writers.METRICS_VISIBLE_MS)
            for row in zip(*(batch.column(name).to_pylist() for name in ("create_time", *schema.METRICS_VALUES)),
                           strict=True) if row[1]]


def metrics_months(market: files.Market, symbol: str, low_ms: int, high_ms: int) -> list[date]:
    """The months meeting [low_ms, high_ms) imported: those whose metrics file has the contract, with rows or none (market.metrics)."""
    return [clock.ms_day(entry.start_ms) for entry in files.entries(market, "metrics", [symbol], low_ms, high_ms)]


def index_rows(market: files.Market, market_day: str, table: str, symbol: str, low_ms: int, end_ms: int) -> tuple[np.ndarray, np.ndarray]:
    """(opens, closes) of the stored 5-minute klines of `table` (engine.index_klines.SERIES) that open at or after low_ms and
    whose close is delivered before end_ms, in time order. A month not imported exports none; the runner refuses it."""
    read = [(batch.column("ts_open").to_numpy(), batch.column("close").to_numpy()) for batch in files.read_table(
        market, market_day, table, [symbol], low_ms, end_ms - (index_klines.STEP_NS + index_klines.VISIBLE_NS) // 1_000_000)]
    opens, closes = (np.concatenate([np.empty(0, np.int64), *(part[at] for part in read)]) for at in (0, 1))
    return opens, closes


# market.export_episode

def export_episode(job: dict) -> dict:
    """market.export_episode: one contract's Catalogs for the window under `job['path']`; returns its receipt.

    Written into a new directory beside the window, not in it (every file in the window is part of a replay's input
    identity), and renamed into place whole: two processes exporting the same cache key never write into one
    directory, and a failure leaves what was there. The directory lies in `job['work']` when the export gives one, which
    it removes however its workers end."""
    target = Path(job["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    work = Path(job.get("work", target.parent.parent)) / f"{WORK}{target.parent.name}-{target.name}-{uuid.uuid4().hex}"
    work.mkdir()
    try:
        receipt = _export_episode(job, work)
        return _placed(work, target) or receipt
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _placed(work: Path, target: Path) -> dict | None:
    """Rename the complete export `work` to `target`; the receipt of the one another process put there first, if any."""
    while True:
        try:
            work.rename(target)
            return None
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
        found = complete(target)
        if found:  # another process put the same export in place first; a reader may be using it
            return found
        stale = work.with_name(work.name + "-stale")  # a partial directory an older exporter left
        try:
            target.rename(stale)
        except FileNotFoundError:
            continue
        shutil.rmtree(stale, ignore_errors=True)


def _received(last: dict, received: Mapping[int, Mapping | None]) -> dict:
    """A contract's stored one-minute bars as a run received them, for its comparison's second replay: without those
    it never got, the others with its values and, where given, when it had them (`came`; export_catalogs)."""
    closes = (last["ts_open"] + MINUTE - 1) * 1_000_000
    last = {name: values.copy() for name, values in last.items()} | {"came": closes.astype(np.int64)}
    for at in np.flatnonzero(np.isin(closes, [close for close, values in received.items() if values])):
        for name, value in received[int(closes[at])].items():  # type: ignore[union-attr]
            last[name][at] = value if name == "came" else int(
                Decimal(value).scaleb(series.VOLUME_SCALE if name == "volume" else series.PRICE_SCALE))
    last["came"] = np.maximum.accumulate(last["came"])  # the bars after a late one waited behind it
    kept = ~np.isin(closes, [close for close, values in received.items() if not values])
    return {name: values[kept] for name, values in last.items()}


def _export_episode(job: dict, path: Path) -> dict:
    from nautilus_trader.model import InstrumentId
    from nautilus_trader.persistence import ParquetDataCatalog
    symbol, market_day, start_ns, end_ns = job["symbol"], job["market_day"], job["start_ns"], job["end_ns"]
    start, end = start_ns // 1_000_000, end_ns // 1_000_000
    market = files.open_market(job["profile"], "reader")
    stored = job.get("history") or history.contract_history(market, market_day, [symbol], start)[symbol]
    cuts = job.get("cuts") or history.piece_cuts(job.get("episodes"))
    terms = instrument.terms(market, job.get("terms_day") or market_day, symbol,
                             any(first is not None for first, _ in stored["edges"].values()))
    bars = (history.kept_series(Path(job["bars"]), symbol) if "bars" in job  # its export's one read of each file
            else history.read_series(market, market_day, symbol, start, end))
    raw: dict[str, Any]
    raw = {"last": bars["LAST"], "mark": bars["MARK"],
           "funding": coverage.read_funding(market, market_day, symbol, start, end)}
    require_funding_files(market, symbol, raw["last"]["ts_open"])
    months = job["months"] if "months" in job else [month for month, member in universe.months_of(market, market_day)
                                                    if member == symbol]
    facts = coverage.coverage_facts(market_day, symbol, start, end, raw["last"], raw["mark"], raw["funding"],
                                    stored["edges"], months)
    split = lifecycle.split_episodes(symbol, job.get("episodes"), raw, start_ns, end_ns)
    first = job.get("klines_from")  # no month file before it holds the contract: not opened
    venue = klines.stored(market, market_day, symbol, end, first)  # each piece's own: piece_cuts
    tracks = job["tracks"]
    flows = kline_flow.stored(market, market_day, symbol, end, first) if "kline_flow" in tracks else None
    places, grid = writers.price_grid(stored, terms["price_increment"])
    precision = writers.price_precision(terms["price_increment"], places, grid)
    size_increment = instrument.decimals(terms["size_increment"])
    pieces, record = [], None
    for piece, (cut_low, cut_high) in zip(split, cuts, strict=True):
        last, mark = piece["last"], piece["mark"]
        if job.get("received"):
            last = _received(last, job["received"])
        made, record = instrument.build_instrument(symbol, terms, precision, piece["instrument_id"], on_grid=grid)
        if piece["episode"] is not None and piece["episode"]["sources"]:  # an inferred price: engine.settle_at
            lifecycle.require_native_price(piece["episode"], made, start_ns, end_ns)
        root = path / piece["catalog_dir"] if piece["catalog_dir"] else path
        root.mkdir(parents=True, exist_ok=True)
        catalog = ParquetDataCatalog(str(root))
        catalog.write_instruments([made])
        iid = InstrumentId.from_str(piece["instrument_id"])
        mark_precision = max(precision, writers.needed_decimals(mark["close"], series.PRICE_SCALE))
        first_ms = max(start, -(-piece["low_ns"] // 1_000_000))
        piece_end = piece["high_ns"] // 1_000_000 if piece["high_ns"] is not None else None
        quoted = writers.write_quotes(catalog, iid, quote_rows(market, market_day, symbol, terms["price_increment"], first_ms, piece_end,
                                                       end), precision, terms["max_quantity"], size_increment) if "quote" in tracks else 0
        trades = writers.write_trades(catalog, iid, trade_rows(market, market_day, symbol, first_ms, piece_end, end), precision,
                              size_increment) if "trade" in tracks else None
        metrics = writers.write_metrics(root, str(iid), metrics_rows(market, market_day, symbol, first_ms, piece_end, end),
                                        metrics_months(market, symbol, first_ms, end if piece_end is None else min(piece_end, end))) \
            if "metrics" in tracks else None
        counts = {"last": writers.write_bars(catalog, f"{iid}-1-MINUTE-LAST-EXTERNAL", last, MINUTE, precision, size_increment),
                  "mark": writers.write_marks(catalog, iid, mark, MINUTE, mark_precision),
                  "quote": quoted,
                  "funding": writers.write_funding(root, str(iid), piece["funding"]),
                  "instrument_close": 0, "instrument_status": 0}
        flowed = 0
        for interval, own in klines.inside(venue, cut_low, cut_high).items():  # not counted; a replay streams the declared periods'
            writers.write_bars(catalog, f"{iid}-{klines.PERIODS[interval]}-LAST-EXTERNAL", own, schema.KLINE_INTERVALS[interval],
                       precision, size_increment)
            if flows is not None:  # only on request, as trades; every period's, so a source is free to declare any
                flowed += writers.write_kline_flow(root, f"{iid}-{klines.PERIODS[interval]}-LAST-EXTERNAL", own, flows.get(interval),
                                                   schema.KLINE_INTERVALS[interval], precision, size_increment)
        if flows is not None:
            counts["kline_flow"] = flowed
        if trades is not None:  # only on request, so an export without trades keeps its receipt bytes
            counts["trade"] = trades
        if metrics is not None:  # likewise
            counts["metrics"] = metrics
        stop = end if piece_end is None else min(piece_end, end)
        counts.update({table: writers.write_index_klines(root, table, str(iid), *index_rows(market, market_day, table, symbol, first_ms, stop),
                                                         [clock.ms_day(entry.start_ms) for entry in files.entries(market, table, [symbol], first_ms, stop)])
                       for table in tracks if table in index_klines.SERIES})
        if piece["episode"] is not None:
            counts.update(lifecycle.write_lifecycle_events(catalog, piece["episode"], start_ns, end_ns))
        low = max(start, -(-piece["low_ns"] // 1_000_000 // MINUTE) * MINUTE)
        high = min(end, piece["high_ns"] // 1_000_000 // MINUTE * MINUTE) if piece["high_ns"] is not None else end
        held = series.missing_intervals(last["ts_open"], low, high, MINUTE) if low < high else {"missing_count": 0}
        opens = piece["last"]["ts_open"]  # those a run lost too: where it lost its last ones, the data does not end
        pieces.append({"index": piece["index"], "instrument_id": piece["instrument_id"],
                       "catalog_dir": piece["catalog_dir"], "counts": counts,
                       "first_bar_ns": int((opens[0] + MINUTE - 1) * 1_000_000) if len(opens) else None,
                       "last_bar_ns": int((opens[-1] + MINUTE - 1) * 1_000_000) if len(opens) else None,
                       "missing_minutes": held["missing_count"],
                       "last_mark_unmatched": int(len(np.setxor1d(opens, mark["ts_open"]))),
                       "price_precision": precision, "price_precision_widened": record["price_precision_widened"],
                       "mark_precision": mark_precision, "quote_size": terms["max_quantity"] if quoted else None,
                       "episode": piece["episode"]})
    assert record is not None  # split_episodes returns at least one piece
    receipt = {"format": FORMAT, "symbol": symbol, "market_day": market_day, "timeframe": TIMEFRAME, "start_ns": start_ns,
               "end_ns": end_ns, "coverage": facts, "terms_source": record["terms_source"],
               "terms_observed_at": record["terms_observed_at"], "historical_terms": record["historical_terms"],
               "assumed": record["assumed"], "pieces": pieces}
    if "metrics" in tracks:
        receipt["metrics_rule"] = writers.METRICS_RULE
    if not index_klines.SERIES.keys().isdisjoint(tracks):
        receipt["index_rule"] = writers.INDEX_RULE
    (path / "export.json").write_text(json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8")
    return receipt


def complete(path: Path) -> dict | None:
    """The receipt of a complete cached export, or None."""
    try:
        found = json.loads((path / "export.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("format") == FORMAT and found.get("pieces") else None


def _linked(kept: Path, path: Path) -> dict | None:
    """The receipt of the complete export `kept` once `path` holds hard links to its files (or is it); None when
    `kept` is not complete. Linked beside the window and renamed into it whole, as export_episode writes."""
    found = complete(kept)
    if found and kept != path and not complete(path):
        beside = path.parent.parent / f"{WORK}{path.parent.name}-{path.name}-{uuid.uuid4().hex}"
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(kept, beside, copy_function=os.link)
            _placed(beside, path)
        finally:
            shutil.rmtree(beside, ignore_errors=True)
    return found


def default_cache() -> Path:
    return Path(tempfile.gettempdir()) / "trade-market-catalog"


ROOT = Path(__file__).resolve().parents[1]
# The exporter's implementation: the market modules an export runs and the dependency lock.
EXPORTER_FILES = ("engine/index_klines.py", "market/aggtrades.py", "market/coverage.py", "market/export.py", "market/history.py", "market/importers.py", "market/instrument.py",
                  "market/kline_flow.py", "market/klines.py", "market/lifecycle.py", "market/metrics.py", "market/quotes.py", "market/series.py", "market/sources.py", "market/store.py", "market/tracks.py", "market/universe.py",
                  "market/files.py", "market/schema.py", "market/writers.py", "uv.lock")


def exporter_sha256() -> str:
    """The total hash of the exporter files, each file's SHA-256 sorted by path; part of the cache key."""
    digests = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in EXPORTER_FILES}
    return hashlib.sha256(json.dumps(dict(sorted(digests.items())), sort_keys=True, separators=(",", ":"))
                          .encode()).hexdigest()


# market.export_catalogs

def files_read(market: files.Market, market_day: str, symbols: list[str], end_ms: int, optional: tuple[str, ...]
               ) -> dict[str, str]:
    """By contract of `symbols`, the hash of the path, size and modification time of the files its export at
    `market_day` before `end_ms` reads, those with rows of it and those every contract shares, and the universe months it lists in
    export.json (every one at the market day): a month filled in later
    changes what a market day holds, and the stat is all this costs. Of bar an
    export reads every file through the market day (contract_history), so those after `end_ms` count too,
    but for the month the market day falls inside: each day's import writes that file again, and it refuses to change a
    row held before (store._import), so no import changes what the market day reads of it."""
    stops = {table: min(files.day_end(table, market_day), end_ms)
             for table in ("instrument", "bar", "funding", "kline", *optional)}
    stops["bar"] = max(stops["bar"], clock.day_ms(clock.ms_day(files.day_end("bar", market_day)).replace(day=1)))
    stops["universe_month"] = files.day_end("universe_month", market_day)  # every member month, whatever the end
    stats: dict[str | None, list] = {}
    stat = functools.cache(lambda relative: (market.root / relative).stat())
    for table, stop in stops.items():
        for entry in files.entries(market, table, symbols, None, stop):
            found = stat(entry.relative)
            stats.setdefault(entry.symbol, []).append((entry.relative, found.st_size, found.st_mtime_ns))
    return {symbol: hashlib.sha256(json.dumps([stats.get(None), stats.get(symbol)]).encode()).hexdigest()
            for symbol in symbols}


CPU_LIMIT = Path("/sys/fs/cgroup/cpu.max")
MOST_WORKERS = 4  # an export's processes at most (paper.compare: one for an in-run comparison)
SCAN_MEMORY = 2**29  # a halts scan's worker holds one bar file's rows of every contract: 0.31 GiB at its peak (#6178)


def worker_memory(contracts: int, start_ns: int, end_ns: int, ticks: bool) -> int:
    """The bytes one worker of an export of `contracts` over [start_ns, end_ns) holds at its peak, with quotes or
    trades (`ticks`) or bars alone: it keeps what it read of the window and, of the whole history, one bar file's rows
    of every contract. Fitted over its peaks in a container (VmHWM, GiB, #6178): bars of one contract 0.67 over one
    month, 0.75 over six, 0.83 over twelve and 0.95 over three years, of 64 contracts over six months 0.89, of 298
    over three years 1.25; with quotes 0.80 over one month and 0.96 over twelve, with trades too 1.19 over three."""
    years = (end_ns - start_ns) / (365 * DAY * 1_000_000)
    return int((0.8 + 0.1 * years + 0.001 * contracts + 0.4 * ticks) * 2**30)


def usable_workers() -> int:
    """How many processes a pass over the market's month files runs at most (an export, the lifecycle's halts scan):
    MOST_WORKERS and the whole CPUs this process may use (its affinity cut to its cgroup's CPU quota, `docker run
    --cpus`). How many of them its container's memory holds beside its other work is shared.pools.room's to say."""
    count = min(MOST_WORKERS, os.process_cpu_count() or 1)
    try:  # no cgroup v2 limit to read: a workstation's own process
        quota, period = CPU_LIMIT.read_text().split()
        return count if quota == "max" else min(count, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        return count


def export_catalogs(profile: dict, at: str | None, symbols: list[str], start_ns: int, end_ns: int,
                    episodes: dict[str, list[dict]] | None = None, lifecycle_files: dict[str, bytes] | None = None,
                    fresh: bool = False, root: Path | None = None, workers: int | None = None, *,
                    tracks: tuple[str, ...] = (), split_halts: bool = True, terms_day: str | None = None,
                    settlements: Mapping[str, tuple[int, str]] | None = None,
                    notices: Mapping[str, int] | None = None,
                    bars: Mapping[str, Mapping[int, Mapping | None]] | None = None) -> dict:
    """market.export_catalogs: each contract's Catalogs and receipt at one market day for [start_ns, end_ns),
    from the cache unless `fresh`; the lifecycle evidence files are copied under lifecycle-evidence/.
    `tracks` (market.tracks) adds to the bars, marks, funding and klines what it names, each with its count: the inferred
    quotes, every stored aggregate trade as a TradeTick, every visible metrics row and the closes of an index kline
    series (the receipt names either's visibility rule), and the trades, quote volume and taker buys of every kline.
    `split_halts=False` keeps a contract that halted and traded again whole, as a Paper or Live run trades it;
    `terms_day`, a market day at or before the export's, gives each instrument the terms observed by then instead of by
    the export's day, as a Live run trades on its manifest's terms (live.compare): an
    old day's export then stays the same at every later market day; all other inputs are unchanged.
    `settlements` ends each contract it names at the time (ns) and price a Paper run settled it at (engine.settlement),
    and `notices` gives each its PRE_CLOSE when a Paper or Live run did (engine.delisting), for that run's comparison
    only: always a fresh export of whole contracts. `bars` gives that run's one-minute bars where they were not
    the archive's, by close (ns; crosscheck.causes.received): one it never received is left out (None), another takes its values, and one with `came` (ns) reaches the source and the venue then. Its marks, klines and funding stay.
    """
    step = MINUTE * 1_000_000
    if type(start_ns) is not int or type(end_ns) is not int or start_ns >= end_ns or start_ns % step or end_ns % step:
        raise refuse("INTERVAL_INVALID", f"export window [{start_ns}, {end_ns}) is not a positive one-minute interval",
                     missing=("start", "end"))
    if not symbols or len(set(symbols)) != len(symbols):
        raise refuse("EMPTY_SYMBOLS", "export needs each contract once", missing=("symbols",))
    for symbol in symbols:  # a name is a directory of the window: never a path
        lifecycle.native_symbol(symbol)
    market = files.open_market(profile, "reader")
    market_day = files.resolve_day(market, at)
    if terms_day is not None:
        asked, terms_day = terms_day, files.resolve_day(market, terms_day)
        if terms_day > market_day:
            raise refuse("MARKET_DAY_UNRESOLVED", f"terms day {asked} is after the export's market day {market_day}",
                         missing=(asked,))
    if settlements and (episodes or not fresh) or (notices or bars) and (episodes or not fresh or split_halts):
        raise refuse("EPISODE_SHAPE", "a run's settlements, notices and own bars go with a fresh export without a "
                                      "lifecycle bundle")
    if fresh:
        if root is not None:
            Path(root).mkdir(parents=True, exist_ok=True)
        window = Path(tempfile.mkdtemp(prefix="market-export-", dir=root))
        leftovers.guard(window)  # removed by registration.inputs.cleanup, or when this process ends
    else:
        cache = Path(root or default_cache()) / market_day
        made = (f"{start_ns}-{end_ns}{''.join(f'-{name}' for name in tracks)}{'' if split_halts else '-h0'}"
                f"{f'-T{terms_day}' if terms_day else ''}-x{exporter_sha256()[:16]}-f")
        read = files_read(market, market_day, symbols, end_ns // 1_000_000,
                          tuple(table for name in tracks for table in TRACKS[name]))

        def marked(value) -> str:
            return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]
        # A contract's export depends on its own files and episodes only, so it is kept by them, and a set of contracts
        # is their union: the set's folder holds hard links to each one's files.
        listed = episodes or {}
        own = {symbol: cache / (made + read[symbol][:16] + (f"-e{marked(listed[symbol])}" if symbol in listed else "")
                                ) / symbol for symbol in symbols}
        key = made + marked(sorted(path.parent.name for path in own.values()))
        if lifecycle_files:
            key += "-l" + marked({name: hashlib.sha256(data).hexdigest() for name, data in lifecycle_files.items()})
        window = cache / key
        facts = cache / f"history-x{exporter_sha256()[:16]}-f"
    receipts: dict[str, dict] = {}
    jobs: list[dict[str, Any]] = []
    for symbol in symbols:
        found = None if fresh else complete(window / symbol) or _linked(own[symbol], window / symbol)
        if found:
            receipts[symbol] = found
        else:
            jobs.append({"profile": profile, "market_day": market_day, "symbol": symbol, "start_ns": start_ns,
                         "end_ns": end_ns, "path": str(window / symbol if fresh else own[symbol]),
                         "tracks": tracks, "terms_day": terms_day, "received": (bars or {}).get(symbol)})
    work = window.with_name(f"{WORK}{window.name}-{uuid.uuid4().hex}")
    try:
        if jobs:
            print(f"exports the market data of {len(jobs)} contracts", file=sys.stderr, flush=True)  # a task's progress
            work.mkdir(parents=True)
            leftovers.guard(work)  # a killed worker, or this process's own end, runs no worker's finally
            missed = [job["symbol"] for job in jobs]
            unlisted = [symbol for symbol in missed if symbol not in (episodes or {})]
            months: dict[str, list] = {symbol: [] for symbol in missed}
            for month, member in universe.months_of(market, market_day):
                if member in months:
                    months[member].append(month)
            since: dict[str, int] = {}
            for entry in files.entries(market, "kline", missed, None, end_ns // 1_000_000):  # in start order
                since.setdefault(str(entry.symbol), entry.start_ms)
            for job in jobs:
                job["months"], job["work"], job["klines_from"] = months[job["symbol"]], str(work), since.get(job["symbol"])
            each = worker_memory(len(jobs), start_ns, end_ns, not TICKS.isdisjoint(tracks))
            with pools.room(each, workers or usable_workers(), "the export") as count, \
                    pools.worker_pool(count, computes=True) as pool:
                # A contract no bundle lists ends where its stored trades halt at the window's end (unsplit: halt for
                # good, at the market day's end) and, split, is split where they halted and traded again before it.
                end_ms, closes = end_ns // 1_000_000, files.day_end("bar", market_day) + MINUTE
                point = min(end_ms, closes) if split_halts else closes
                halts: dict[str, list[tuple[int, int]]] = {}
                stops: dict[str, int | None] = {}
                # One read of each bar file for every contract (a file holds them all), not one per contract. A listed
                # contract's spans its bundle leaves out are derived from the same halts (listed_spans).
                stored = history.contract_history(market, market_day, missed, start_ns // 1_000_000, pool,
                                                  (end_ms, work / "bars"), None if fresh else facts)
                for symbol in unlisted:
                    spans = stored[symbol]["halts"]
                    halts[symbol] = [(stop, up) for stop, up in spans if split_halts and up is not None and up < end_ms]
                    stops[symbol] = next((stop for stop, up in spans
                                          if stop < end_ms and (up is None or up >= point - MINUTE)), None)
                firsts = {symbol: stored[symbol]["edges"]["LAST"][0] for symbol in unlisted}
                later = lifecycle.listed_later(firsts, instrument.listings(
                    market, [symbol for symbol, first in firsts.items() if first is None or first >= end_ms]), end_ms)
                for job in jobs:
                    symbol = job["symbol"]
                    if symbol in (episodes or {}):
                        job["episodes"] = lifecycle.listed_spans(symbol, (episodes or {})[symbol],
                                                                 stored[symbol]["halts"])
                        job["cuts"] = history.piece_cuts(job["episodes"])
                    elif symbol in (settlements or {}):
                        at_ns, price = (settlements or {})[symbol]
                        job["episodes"] = [lifecycle.derived_episode(symbol, lifecycle.native_symbol(symbol), at_ns, price=price)]
                        job["cuts"] = history.piece_cuts(job["episodes"])
                    elif symbol in later:
                        job["episodes"] = [lifecycle.derived_episode(symbol, lifecycle.native_symbol(symbol), None,
                                                                     later[symbol] * 1_000_000)]
                        job["cuts"] = history.piece_cuts(job["episodes"])
                    else:
                        job["episodes"], job["cuts"] = lifecycle.trading_spans(symbol, halts.get(symbol, []), stops.get(symbol),
                                                                     start_ns, end_ns)
                    if symbol in (notices or {}):  # a whole contract: at most one episode
                        whole = job["episodes"] or [lifecycle.derived_episode(symbol, lifecycle.native_symbol(symbol), None)]
                        job["episodes"] = [lifecycle.noticed_episode(whole[0], (notices or {})[symbol])]
                    job["history"], job["bars"] = stored[symbol], str(work / "bars")
                for receipt in pool.map(export_episode, jobs):
                    receipts[receipt["symbol"]] = receipt
                    if not fresh:
                        _linked(own[receipt["symbol"]], window / receipt["symbol"])
        for name, data in sorted((lifecycle_files or {}).items()):
            target = window / "lifecycle-evidence" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    except BaseException:
        if fresh:  # a failed export leaves no partial directory (a cached one keeps no receipt for the failure)
            leftovers.release(window)
        raise
    finally:
        leftovers.release(work)
    return {"market_day": market_day, "root": str(window), "exported": len(jobs), "cached": len(symbols) - len(jobs),
            "receipts": {symbol: receipts[symbol] for symbol in symbols}}
