"""Export one market day as Nautilus ParquetDataCatalogs for a replay window (`market.export_catalogs`,
`market.export_episode`, `market.split_episodes`, `market.native_symbol`, `market.write_bars`, `market.write_marks`, `market.write_quotes`, `market.write_funding`, `market.write_metrics`).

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

from concurrent.futures import ProcessPoolExecutor
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
import errno
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
import uuid

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from engine.config import EXECUTION_BAR_MINUTES, SYMBOL
from market import coverage, files, history, instrument, klines, lifecycle, quotes, series, universe
from market.sources import DAY, MINUTE
from shared import clock
from shared.refusals import refuse


NAUTILUS_SCALE = 16  # Nautilus high-precision Catalog decimals: decimal128(38, 16)
CHUNK = 250_000
TIMEFRAME = f"{EXECUTION_BAR_MINUTES}m"  # the replay's execution bars
FORMAT = coverage.FORMAT
COLUMNS = series.COLUMNS
VENUE = "BINANCE"


# market.native_symbol

def native_symbol(symbol: str, episode: int | None = None) -> str:
    """market.native_symbol: the engine instrument id of a public contract name and an optional episode number; a
    non-ASCII coin is spelled by its UTF-8 bytes."""
    if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol) or not symbol.endswith("USDT") or symbol == "USDT":
        raise refuse("SYMBOL_SHAPE", f"{symbol!r} is no USDT perpetual name the engine can identify",
                     missing=(str(symbol),))
    if episode is not None and (type(episode) is not int or episode < 1):
        raise refuse("EPISODE_INDEX", f"episode {episode!r} is not a positive integer", missing=(str(episode),))
    coin = symbol.removesuffix("USDT")
    ascii_coin = coin if coin.isascii() else "X" + coin.encode().hex().upper()
    suffix = f"-E{episode}" if episode is not None else ""
    return f"{ascii_coin}USDT{suffix}-PERP.{VENUE}"


# market.split_episodes

def _inside(bars: dict, low: int, high: int | None) -> dict:
    """The bars whose whole minute lies in [low, high) (milliseconds; no upper bound without `high`)."""
    opens = bars["ts_open"]
    keep = opens >= low
    if high is not None:
        keep &= opens + MINUTE - 1 < high
    return _keep(bars, keep)


def _keep(bars: dict[str, np.ndarray], keep: np.ndarray) -> dict[str, np.ndarray]:
    return {name: values[keep] for name, values in bars.items()}


def split_episodes(symbol: str, episodes: list[dict] | None, series_: dict, start_ns: int, end_ns: int) -> list[dict]:
    """market.split_episodes: the pieces of one contract; with lifecycle episodes (market.validate_lifecycle's, in
    time order), one native contract per episode holding only its complete minutes and the funding settled inside it;
    with one derived episode (market.derived_episode), the contract itself from its resumption and up to its stop."""
    if not episodes:
        return [{"index": None, "instrument_id": native_symbol(symbol), "episode": None, "low_ns": start_ns, "high_ns": end_ns, "catalog_dir": "", **series_}]
    if len(episodes) == 1 and episodes[0].get("sources") == []:  # derived (market.derived_episode): the contract itself
        episode, stop = episodes[0], lifecycle.termination(episodes[0])
        low = episode["start_ns"] // 1_000_000
        if (stop is None and not low) or episode["instrument_id"] != native_symbol(symbol):
            raise refuse("EPISODE_SHAPE", f"the derived episode of {symbol} is {episode['instrument_id']} without a stop "
                                          "or a resumption", missing=(symbol,))
        cut = None if stop is None else stop // 1_000_000
        return [{"index": None, "instrument_id": episode["instrument_id"], "episode": episode,
                 "low_ns": max(start_ns, episode["start_ns"]), "high_ns": end_ns if stop is None else stop,
                 "catalog_dir": "", "last": _inside(series_["last"], low, cut),
                 "mark": _inside(series_["mark"], low, cut),
                 "funding": [(at, rate) for at, rate in series_["funding"] if at >= low and (cut is None or at < cut)]}]
    pieces: list[dict] = []
    for index, episode in enumerate(episodes, start=1):
        native = native_symbol(symbol, index)
        if episode.get("instrument_id") != native:
            raise refuse("EPISODE_SHAPE",
                         f"episode {index} of {symbol} is {episode.get('instrument_id')}, not {native}",
                         missing=(symbol,))
        low = episode["start_ns"] // 1_000_000
        ended = lifecycle.termination(episode)
        high = ended // 1_000_000 if ended is not None else None
        pieces.append({"index": index, "instrument_id": native, "episode": episode, "low_ns": episode["start_ns"], "high_ns": ended,
                       "catalog_dir": f"episode-{index}", "last": _inside(series_["last"], low, high),
                       "mark": _inside(series_["mark"], low, high),
                       "funding": [(at, rate) for at, rate in series_["funding"]
                                   if at >= low and (high is None or at < high)]})
    return pieces


def trading_spans(symbol: str, halts: list[tuple[int, int]], stop: int | None, start_ns: int, end_ns: int
                  ) -> tuple[list[dict], list[tuple[int, int | None]]]:
    """market.trading_spans: (derived episodes, the kline cut of each piece) of a contract no bundle lists, from
    where its stored trades halted and resumed before the window's end and where they are halted at it
    (market.trade_halts). Only the spans of trading that meet the window [start_ns, end_ns) become pieces: one
    stays the contract itself, several are numbered in time order. A span's klines start with the span."""
    edges = [0, *(resumed for _, resumed in halts)]
    # A resumption in the window's last minute ends the span `stop` names: the newest span has traded since.
    ends: list[int | None] = [*(stopped for stopped, _ in halts), stop if stop is not None and stop > edges[-1] else None]
    start, end = start_ns // 1_000_000, end_ns // 1_000_000
    spans = list(zip(edges, ends, strict=True))
    inside = [(low, high) for low, high in spans if low < end and (high is None or high > start)] or spans[-1:]
    # A resumption in the window's first month is stated too: that month's members were fixed before it.
    month = clock.day_ms(clock.ms_day(start).replace(day=1))
    if len(inside) == 1 and inside[0][0] < month and inside[0][1] is None:
        return [], inside
    return [lifecycle.derived_episode(symbol, native_symbol(symbol, index if len(inside) > 1 else None),
                                      None if high is None else high * 1_000_000,
                                      low * 1_000_000 if low >= month else 0)
            for index, (low, high) in enumerate(inside, start=1)], inside


def listed_spans(symbol: str, listed: list[dict], halts: list[tuple[int, int | None]]) -> list[dict]:
    """The episodes of a contract a lifecycle bundle lists (`listed`, market.validate_lifecycle's) over every span of
    trading of its stored trades (market.trade_halts at the bundle's market day, which numbered them): a span the
    bundle leaves out (its notices did not give its start or end, market.notice_episodes) gets a derived episode
    (market.derived_episode) from its first traded minute up to its stop, under the number it has."""
    given = {episode["instrument_id"]: episode for episode in listed}
    spans = len(halts) + (not halts or halts[-1][1] is not None)
    found = []
    for number in range(1, spans + 1):
        instrument_id = native_symbol(symbol, number)
        if instrument_id in given:
            found.append(given.pop(instrument_id))
            continue
        stop = halts[number - 1][0] if number <= len(halts) else None
        resumed = 0 if number == 1 else halts[number - 2][1] or 0
        found.append(lifecycle.derived_episode(symbol, instrument_id, None if stop is None else stop * 1_000_000,
                                               resumed * 1_000_000))
    if given:
        raise refuse("EPISODE_SHAPE", f"{symbol}: the lifecycle bundle lists {', '.join(sorted(given))}, which the "
                                      "stored trades of its market day do not number", missing=(symbol,))
    return found


# Writing a Catalog (market.write_bars, market.write_marks, market.write_funding)

def needed_decimals(values: np.ndarray, scale: int) -> int:
    """The fewest decimals that represent every integer at `scale` exactly."""
    for places in range(scale + 1):
        if not len(values) or not np.any(values % 10 ** (scale - places)):
            return places
    return scale


def on_grid(values: np.ndarray, increment: str, scale: int) -> bool:
    """Whether every integer at `scale` is a whole multiple of `increment`; an increment finer than the
    scale's quantum counts as off the grid, which only widens the step to the prices' precision."""
    step = Decimal(increment).scaleb(scale)
    return step == step.to_integral_value() and (not len(values) or not np.any(values % int(step)))


def price_grid(stored: dict, increment: str) -> tuple[int, bool]:
    """(decimals, on grid) of a contract's one-minute LAST prices stored by the market day (`stored`, one contract's
    `market.contract_history`): the fewest decimals that represent the contract's whole history, and whether every price
    from the window's start (a window's first minute, its warm-up included) to the market day is a whole
    multiple of `increment`. The tick a window trades on is thereby the one in force from its start on, as Paper and
    Live trade on it, and depends on the market day and the window's start but never on its end: a window that
    reaches back before the contract's last minute off the terms' tick (BTCUSDT: 0.01 until 2022-02, then a few stray
    minutes to 2024-08) widens to the prices' finest step, which Nautilus needs to match every bar
    (docs/plans/trust-boundary-deferred.zh.md). Every price divides by a power of ten or the tick exactly when their
    greatest common divisor does, so the history keeps only that."""
    if not stored["rows"]:
        return 0, True
    places = needed_decimals(np.array([stored["gcd"]], np.int64), series.PRICE_SCALE)
    return places, on_grid(np.array([stored["gcd_start"]], np.int64), increment, series.PRICE_SCALE)


def price_precision(increment: str, places: int, grid: bool) -> int:
    """The price precision of a contract's export from `price_grid`'s (places, on grid): on the tick's grid the tick's
    decimals as written (Binance's display precision) or more; off it, the decimals the prices need, as a tick written
    '0.0001000' over history on 0.00001 widens to 0.00001, not to its written 0.0000001."""
    return max(instrument.decimals(increment) if grid else instrument.tick_decimals(increment), places)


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


def _exact(values: np.ndarray, scale: int, precision: int) -> bool:
    return precision >= scale or not len(values) or not np.any(values % 10 ** (scale - precision))


def nautilus_decimal(values: np.ndarray, scale: int) -> pa.Array:
    """Integers at `scale` as the Catalog's price and size column (decimal128(38, 16))."""
    words = np.empty((len(values), 2), np.int64)
    words[:, 0], words[:, 1] = values, values >> 63
    decimal = pa.Array.from_buffers(pa.decimal128(38, scale), len(values), [None, pa.py_buffer(words.tobytes())])
    return pc.cast(decimal, pa.decimal128(38, NAUTILUS_SCALE), safe=True)


def write_bars(catalog, bar_type: str, bars: dict[str, np.ndarray], step_ms: int, price_precision: int,
               size_precision: int) -> int:
    """market.write_bars: integer bars (series.PRICE_SCALE, VOLUME_SCALE) as engine external Bars, each event at its
    close."""
    price_scale, volume_scale = series.PRICE_SCALE, series.VOLUME_SCALE
    from nautilus_trader.persistence import BarDataWrangler
    ts = (bars["ts_open"].astype(np.int64) + step_ms - 1) * 1_000_000
    if len(ts) > 1 and not np.all(np.diff(ts) > 0):
        raise refuse("SERIES_UNSORTED", f"{bar_type}: bar closes are not strictly increasing", missing=(bar_type,))
    if not all(_exact(bars[name], price_scale, price_precision) for name in ("open", "high", "low", "close")) or \
            not _exact(bars["volume"], volume_scale, size_precision):
        raise refuse("EXPORT_INEXACT",
                     f"{bar_type}: a price or volume is not exact at precision {price_precision}/{size_precision}",
                     missing=(bar_type,))
    if not len(ts):
        return 0
    wrangler = BarDataWrangler(bar_type, price_precision, size_precision)
    instrument_id = bar_type.rsplit("-", 4)[0]
    written = 0
    for offset in range(0, len(ts), CHUNK):
        part = slice(offset, offset + CHUNK)
        stamps = pa.array(ts[part], pa.int64()).cast(pa.timestamp("ns", "UTC"))
        table = pa.table({**{name: nautilus_decimal(bars[name][part], price_scale) for name in ("open", "high", "low", "close")},
                          "volume": nautilus_decimal(bars["volume"][part], volume_scale),
                          "ts_event": stamps, "ts_init": stamps}).replace_schema_metadata(
            {"bar_type": bar_type, "instrument_id": instrument_id, "price_precision": str(price_precision),
             "size_precision": str(size_precision)})
        sink = pa.BufferOutputStream()
        with pa.ipc.new_stream(sink, table.schema) as writer:
            writer.write_table(table)
        converted = wrangler.process_record_batch_bytes(sink.getvalue().to_pybytes())
        catalog.write_bars(converted)
        written += len(converted)
    return written


def write_marks(catalog, instrument_id, bars: dict[str, np.ndarray], step_ms: int, price_precision: int) -> int:
    """market.write_marks: one MarkPriceUpdate per MARK minute's close (series.PRICE_SCALE), at that close."""
    price_scale = series.PRICE_SCALE
    from nautilus_trader.model import MarkPriceUpdate, Price
    ts = (bars["ts_open"].astype(np.int64) + step_ms - 1) * 1_000_000
    if len(ts) > 1 and not np.all(np.diff(ts) > 0):
        raise refuse("SERIES_UNSORTED", f"{instrument_id}: mark times are not strictly increasing",
                     missing=(str(instrument_id),))
    if not _exact(bars["close"], price_scale, price_precision):
        raise refuse("EXPORT_INEXACT", f"{instrument_id}: a mark price is not exact at precision {price_precision}",
                     missing=(str(instrument_id),))
    factor = 10 ** (NAUTILUS_SCALE - price_scale)
    written = 0
    for offset in range(0, len(ts), CHUNK):
        part = slice(offset, offset + CHUNK)
        updates = [MarkPriceUpdate(instrument_id=instrument_id, value=Price.from_raw(int(close) * factor, price_precision),
                                   ts_event=int(t), ts_init=int(t))
                   for close, t in zip(bars["close"][part], ts[part], strict=True)]
        catalog.write_mark_price_updates(updates)
        written += len(updates)
    return written


def write_funding(root: Path, instrument_id: str, rows: list[tuple[int, Decimal]]) -> int:
    """market.write_funding: one engine FundingRateUpdate per settlement, settled at its time.

    The pinned Nautilus has no Python writer for FundingRateUpdate: this is its Catalog layout (the file under
    data/funding_rates/<instrument>/, named by its first and last ts_init, that `ParquetDataCatalog.query` reads)."""
    if not rows:
        return 0
    times = np.array([row[0] for row in rows], dtype=np.int64) * 1_000_000
    if len(times) > 1 and not np.all(np.diff(times) > 0):
        raise refuse("SERIES_UNSORTED", f"{instrument_id}: funding settlement times are not strictly increasing",
                     missing=(instrument_id,))
    try:
        rates = [Decimal(str(row[1])) for row in rows]
    except InvalidOperation as exc:
        raise refuse("FUNDING_RATE_SHAPE", f"{instrument_id}: a funding rate is no decimal",
                     missing=(instrument_id,)) from exc
    if not all(rate.is_finite() for rate in rates):
        raise refuse("FUNDING_RATE_SHAPE", f"{instrument_id}: a funding rate is not finite", missing=(instrument_id,))
    stamps = pa.array(times, pa.int64()).cast(pa.timestamp("ns", "UTC"))
    table = pa.table({
        "rate": pa.array([format(rate.normalize(), "f") for rate in rates], pa.string()),
        "interval": pa.array([None] * len(rows), pa.uint64()), "next_funding_ns": stamps, "ts_event": stamps,
        "ts_init": stamps, "identifier": pa.array([instrument_id] * len(rows), pa.string()),
    }, schema=pa.schema([
        pa.field("rate", pa.string(), False), pa.field("interval", pa.uint64()),
        pa.field("next_funding_ns", pa.timestamp("ns", "UTC")), pa.field("ts_event", pa.timestamp("ns", "UTC"), False),
        pa.field("ts_init", pa.timestamp("ns", "UTC"), False), pa.field("identifier", pa.string())],
        metadata={"type_name": "FundingRateUpdate", "instrument_id": instrument_id}))
    directory = Path(root) / "data" / "funding_rates" / instrument_id
    directory.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, directory / lifecycle.file_name(int(times[0]), int(times[-1])), compression="snappy")
    return len(rows)


def write_quotes(catalog, instrument_id, rows, price_precision: int, size: str | None, size_precision: int) -> int:
    """market.write_quotes: one QuoteTick per inferred best bid/ask state (`rows` yields (ts_ms, bid, ask) integer
    batches in time order, prices at the trade scale they were inferred from); both sizes are `size` at the
    instrument's size precision (its max quantity: no depth is modeled)."""
    from nautilus_trader.model import Price, Quantity, QuoteTick
    scale = files.TRADE_SCALE
    factor = 10 ** (NAUTILUS_SCALE - scale)
    quantity = Quantity.from_str(format(Decimal(size or 0).quantize(Decimal(1).scaleb(-size_precision)), "f"))
    written, last = 0, None
    pending = np.empty((0, 3), dtype=np.int64)

    def flush(part: np.ndarray) -> None:
        nonlocal written
        ticks = [QuoteTick(instrument_id, Price.from_raw(int(bid) * factor, price_precision),
                           Price.from_raw(int(ask) * factor, price_precision), quantity, quantity,
                           int(ts) * 1_000_000, int(ts) * 1_000_000) for ts, bid, ask in part.tolist()]
        catalog.write_quote_ticks(ticks)
        written += len(ticks)

    for batch in rows:
        block = np.array(batch, dtype=np.int64).reshape(-1, 3)
        if not len(block):
            continue
        if size is None:  # inferred terms hold none: a quote to write is refused, never given an assumed size
            raise refuse("QUOTE_SIZE_UNKNOWN", f"{instrument_id}: quote execution sizes each quote at exchangeInfo's "
                         "LOT_SIZE max_quantity, which its terms lack", missing=(str(instrument_id),))
        if not _exact(block[:, 1], scale, price_precision) or not _exact(block[:, 2], scale, price_precision):
            raise refuse("QUOTE_INEXACT", f"{instrument_id}: a quote price is not exact at precision {price_precision}",
                         missing=(str(instrument_id),))
        if (last is not None and block[0, 0] < last) or np.any(np.diff(block[:, 0]) < 0):
            raise refuse("QUOTES_UNSORTED", f"{instrument_id}: quote times go backwards", missing=(str(instrument_id),))
        last = int(block[-1, 0])
        pending = np.concatenate((pending, block))
        while len(pending) >= CHUNK:
            # The catalog keeps each file's closed time interval disjoint from the others, so one millisecond's
            # states (several per trade burst) never straddle two files: a file ends only where the time changes.
            starts = np.flatnonzero(np.diff(pending[:, 0]) > 0) + 1  # where each later millisecond begins
            if not len(starts):
                break  # one millisecond so far: wait for the time to change
            within = starts[starts <= CHUNK]
            cut = int(within[-1] if len(within) else starts[0])  # a millisecond longer than a chunk is one file
            flush(pending[:cut])
            pending = pending[cut:]
    if len(pending):
        flush(pending)
    return written


def _rows(market: files.Market, market_day: str, table: str, symbol: str, low_ms: int, stop_ms: int,
          columns: tuple[str, ...]):
    """One contract's rows of `table` in [low_ms, stop_ms) at `market_day` in key order, as integer (rows, columns)
    arrays."""
    for batch in files.read_table(market, market_day, table, [symbol], low_ms, stop_ms):
        if batch.num_rows:
            yield np.column_stack([batch.column(name).to_numpy(zero_copy_only=False) for name in columns]).astype(np.int64)


def quote_rows(market: files.Market, market_day: str, symbol: str, tick: str, low_ms: int, high_ms: int | None,
               end_ms: int):
    """The quote states of [low_ms, min(high_ms, end_ms)) at `market_day` the stored aggTrades give under the terms'
    increment `tick` (market.quotes.states), as (ts, bid, ask) batches; a month without aggTrades exports none."""
    yield from quotes.states(market, market_day, symbol, Decimal(tick), low_ms, end_ms if high_ms is None else min(end_ms, high_ms))


def write_trades(catalog, instrument_id, rows, price_precision: int, size_precision: int) -> int:
    """market.write_trades: one TradeTick per stored aggregate trade (`rows` yields (ts_ms, agg_trade_id, price,
    quantity, is_buyer_maker) integer batches in time order): the price and quantity exact at the instrument's
    precisions, the aggressor SELL when the buyer made the market (else BUY), the aggregate trade ID as the trade ID;
    a fill row (agg_trade_fill: a raw trade, its ID given negated) has `t` and its raw trade ID, which no aggregate
    trade ID can be. A file never straddles a millisecond or a UTC month."""
    from nautilus_trader.model import AggressorSide, Price, Quantity, TradeId, TradeTick
    factor = 10 ** (NAUTILUS_SCALE - files.TRADE_SCALE)
    written, last, previous = 0, None, None
    pending = np.empty((0, 5), dtype=np.int64)

    def flush(part: np.ndarray) -> None:
        nonlocal written
        ticks = [TradeTick(instrument_id, Price.from_raw(int(price) * factor, price_precision),
                           Quantity.from_raw(int(quantity) * factor, size_precision),
                           AggressorSide.SELL if maker else AggressorSide.BUY,
                           TradeId(str(trade_id) if trade_id >= 0 else f"t{-trade_id}"),
                           int(ts) * 1_000_000, int(ts) * 1_000_000)
                 for ts, trade_id, price, quantity, maker in part.tolist()]
        catalog.write_trade_ticks(ticks)
        written += len(ticks)

    for batch in rows:
        block = np.array(batch, dtype=np.int64).reshape(-1, 5)
        if not len(block):
            continue
        if not (_exact(block[:, 2], files.TRADE_SCALE, price_precision)
                and _exact(block[:, 3], files.TRADE_SCALE, size_precision)):
            raise refuse("TRADE_INEXACT",
                         f"{instrument_id}: a trade price or quantity is not exact at precisions {price_precision}, "
                         f"{size_precision}", missing=(str(instrument_id),))
        if (previous is not None and block[0, 0] < previous) or np.any(np.diff(block[:, 0]) < 0):
            raise refuse("SERIES_UNSORTED", f"{instrument_id}: trade times go backwards", missing=(str(instrument_id),))
        previous = int(block[-1, 0])
        pending = np.concatenate((pending, block))
        while len(pending):
            if last is None or pending[0, 0] >= last:
                last = clock.month_end(int(pending[0, 0]))
            inside = int(np.searchsorted(pending[:, 0], last))
            if inside < len(pending):
                flush(pending[:inside])  # the month ends here: its trades are complete
                pending = pending[inside:]
                continue
            if len(pending) < CHUNK:
                break
            changes = np.flatnonzero(np.diff(pending[:CHUNK + 1, 0]) > 0) if len(pending) > CHUNK else np.empty(0)
            if not len(changes):
                break  # one millisecond longer than a chunk: wait for the time to change
            cut = int(changes[-1]) + 1
            flush(pending[:cut])
            pending = pending[cut:]
    if len(pending):
        flush(pending)
    return written


TRADE_ROW = ("transact_time", "agg_trade_id", "price", "quantity", "is_buyer_maker")


def trade_rows(market: files.Market, market_day: str, symbol: str, low_ms: int, high_ms: int | None, end_ms: int):
    """The stored aggregate trades of [low_ms, min(high_ms, end_ms)) at `market_day`, streamed as (ts, agg_trade_id,
    price, quantity, is_buyer_maker) batches in (time, ID) order; a day holding fill rows (agg_trade_fill) is read
    whole with them in their trade-id place (quotes.merged: a fill row's ID negated, its time never before the
    aggregate's before it). A month without an agg_trade file exports no trade; the runner refuses the months
    (TRADES_MISSING)."""
    stop = end_ms if high_ms is None else min(end_ms, high_ms)
    held = {entry.start_ms for entry in files.entries(market, "agg_trade", [symbol], low_ms, stop)}
    days = sorted({int(at) // DAY * DAY for batch in files.read_table(market, market_day, "agg_trade_fill", [symbol],
                                                                      low_ms, stop)
                   for at in np.unique(batch.column("transact_time").to_numpy())
                   if clock.day_ms(clock.ms_day(int(at)).replace(day=1)) in held})
    at = low_ms
    for day in days:
        if at < day:
            yield from _rows(market, market_day, "agg_trade", symbol, at, day, TRADE_ROW)
        fill = quotes.day_fill(market, market_day, symbol, day)
        assert fill is not None
        whole = (batch.select([*TRADE_ROW, "first_trade_id", "last_trade_id"]) for batch in
                 files.read_table(market, market_day, "agg_trade", [symbol], day, day + DAY))
        for batch in quotes.merged(whole, fill, f"{symbol} {clock.ms_day(day).isoformat()}"):
            times = batch.column("transact_time").to_numpy()
            kept = (times >= max(at, low_ms)) & (times < stop)
            if np.any(kept):
                yield np.column_stack([batch.column(name).to_numpy(zero_copy_only=False)[kept]
                                       for name in TRADE_ROW]).astype(np.int64)
        at = day + DAY
    if at < stop:
        yield from _rows(market, market_day, "agg_trade", symbol, at, stop, TRADE_ROW)


# Open interest and long/short ratios (market/metrics.py): a row stamped create_time describes create_time + 5 min
# (public REST's row of that timestamp) and reaches a strategy 5 minutes later, past REST's publication (at most
# 183 s after its stamp, measured 2026-10-31; docs/plans/binance-open-interest-input.zh.md). Both are whole minutes,
# so a row arrives on a minute boundary: an order it prompts in the bar environment fills at the close of the bar
# that ends there, not at a price older than the decision. Its values are the ones REST shows, which Paper and Live
# read (engine.metrics; docs/plans/binance-metrics-rest-parity.zh.md): open interest as stored, the ratios at REST's 4
# decimals, each account ratio the quotient of its long and short shares, each share rounded to 4 decimals first.
METRICS_RULE = "binance-metrics-visible-v2"
METRICS_DESCRIBES_MS = 5 * MINUTE  # ts_event = create_time + 5 min
METRICS_VISIBLE_MS = 10 * MINUTE  # ts_init = create_time + 10 min
RATIO_PLACES = Decimal("0.0001")
ACCOUNT_RATIOS = ("count_toptrader_long_short_ratio", "count_long_short_ratio")


def shown_ratio(name: str, ratio: Decimal | None) -> Decimal | None:
    """The long/short ratio `name` as Binance's REST shows the archive's `ratio` (None stays None): half-up to 4
    decimals, an account ratio as round(long) / round(short) with long = ratio / (1 + ratio) and short = 1 / (1 +
    ratio). The archive's position ratio has 6 decimals, so one at exactly half a unit of the 4th (about 1 in 90 rows)
    is a tie REST may have resolved either way. An account ratio above 19999 rounds short to 0.0000, a quotient
    REST cannot show: refused (SOURCE_SHAPE), never given a made-up value."""
    if ratio is None:
        return None
    if name not in ACCOUNT_RATIOS:
        return ratio.quantize(RATIO_PLACES, ROUND_HALF_UP)
    with localcontext() as context:
        context.prec = 60
        long = (ratio / (1 + ratio)).quantize(RATIO_PLACES, ROUND_HALF_UP)
        short = (1 / (1 + ratio)).quantize(RATIO_PLACES, ROUND_HALF_UP)
        if not short:
            raise refuse("SOURCE_SHAPE", f"{name}: {ratio} leaves a short share of 0.0000, so REST shows no ratio",
                         missing=(name,))
        return (long / short).quantize(RATIO_PLACES, ROUND_HALF_UP)


def metrics_rows(market: files.Market, market_day: str, symbol: str, low_ms: int, high_ms: int | None,
                 end_ms: int) -> list[tuple]:
    """The stored metrics rows of [low_ms, min(high_ms, end_ms)) at `market_day`: the instant each describes
    (create_time + 5 min) at or after low_ms and its visibility (create_time + 10 min) before the end, so a
    strategy is never handed a row stamped before its input starts. Each as (create_time, sum_open_interest,
    three ratios or None), in time order. A month without a metrics file exports none; the runner refuses the
    months (METRICS_MISSING)."""
    stop = end_ms if high_ms is None else min(end_ms, high_ms)
    return [row for batch in files.read_table(market, market_day, "metrics", [symbol], low_ms - METRICS_DESCRIBES_MS,
                                                 stop - METRICS_VISIBLE_MS)
            for row in zip(*(batch.column(name).to_pylist() for name in ("create_time", *files.METRICS_VALUES)),
                           strict=True)]


def write_metrics(root: Path, instrument_id: str, rows: list[tuple]) -> int:
    """market.write_metrics: one file of the rows under data/metrics/<instrument>/ (named by its first and last
    ts_init), ts_event and ts_init in nanoseconds by the visibility rule and the values as REST shows them (shown_ratio;
    a ratio the archive left empty stays null); the runner streams each row as custom data."""
    if not rows:
        return 0
    stamps = np.array([row[0] for row in rows], dtype=np.int64)
    if len(stamps) > 1 and not np.all(np.diff(stamps) > 0):
        raise refuse("SERIES_UNSORTED", f"{instrument_id}: metrics times are not strictly increasing",
                     missing=(instrument_id,))
    columns = {"ts_event": pa.array((stamps + METRICS_DESCRIBES_MS) * 1_000_000, pa.int64()),
               "ts_init": pa.array((stamps + METRICS_VISIBLE_MS) * 1_000_000, pa.int64())}
    for index, name in enumerate(files.METRICS_VALUES, start=1):
        shown = [row[index] for row in rows] if index == 1 else [shown_ratio(name, row[index]) for row in rows]
        columns[name] = pa.array(shown, pa.decimal128(38, 16))
    table = pa.table(columns).replace_schema_metadata({"type_name": "Metrics", "instrument_id": instrument_id,
                                                       "rule": METRICS_RULE})
    directory = Path(root) / "data" / "metrics" / instrument_id
    directory.mkdir(parents=True, exist_ok=True)
    first, last = int(columns["ts_init"][0].as_py()), int(columns["ts_init"][-1].as_py())
    pq.write_table(table, directory / lifecycle.file_name(first, last), compression="snappy")
    return len(rows)


# market.export_episode

def export_episode(job: dict) -> dict:
    """market.export_episode: one contract's Catalogs for the window under `job['path']`; returns its receipt.

    Written into a new directory beside the window, not in it (every file in the window is part of a replay's input
    identity), and renamed into place whole: two processes exporting the same cache key never write into one
    directory, and a failure leaves what was there."""
    target = Path(job["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    work = target.parent.parent / f".{target.parent.name}-{target.name}-{uuid.uuid4().hex}"
    work.mkdir()
    try:
        receipt = _export_episode(job, work)
        while True:
            try:
                work.rename(target)
                return receipt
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
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _export_episode(job: dict, path: Path) -> dict:
    from nautilus_trader.model import InstrumentId
    from nautilus_trader.persistence import ParquetDataCatalog
    symbol, market_day, start_ns, end_ns = job["symbol"], job["market_day"], job["start_ns"], job["end_ns"]
    start, end = start_ns // 1_000_000, end_ns // 1_000_000
    market = files.open_market(job["profile"], "reader")
    stored = job.get("history") or history.contract_history(market, market_day, [symbol], start)[symbol]
    cuts = job.get("cuts") or history.piece_cuts(job.get("episodes"))
    terms = instrument.terms(market, market_day, symbol, any(first is not None for first, _ in stored["edges"].values()))
    bars = coverage.read_series(market, market_day, symbol, start, end)
    raw: dict[str, Any]
    raw = {"last": bars["LAST"], "mark": bars["MARK"],
           "funding": coverage.read_funding(market, market_day, symbol, start, end)}
    require_funding_files(market, symbol, raw["last"]["ts_open"])
    months = job["months"] if "months" in job else [month for month, member in universe.months_of(market, market_day)
                                                    if member == symbol]
    facts = coverage.coverage_facts(market_day, symbol, start, end, raw["last"], raw["mark"], raw["funding"],
                                    stored["edges"], months)
    split = split_episodes(symbol, job.get("episodes"), raw, start_ns, end_ns)
    venue = klines.stored(market, market_day, symbol, end)  # each piece's own: piece_cuts
    places, grid = price_grid(stored, terms["price_increment"])
    precision = price_precision(terms["price_increment"], places, grid)
    size_increment = instrument.decimals(terms["size_increment"])
    pieces, record = [], None
    for piece, (cut_low, cut_high) in zip(split, cuts, strict=True):
        last, mark = piece["last"], piece["mark"]
        made, record = instrument.build_instrument(symbol, terms, precision, piece["instrument_id"], on_grid=grid)
        if piece["episode"] is not None:
            lifecycle.require_native_price(piece["episode"], made, start_ns, end_ns)
        root = path / piece["catalog_dir"] if piece["catalog_dir"] else path
        root.mkdir(parents=True, exist_ok=True)
        catalog = ParquetDataCatalog(str(root))
        catalog.write_instruments([made])
        iid = InstrumentId.from_str(piece["instrument_id"])
        mark_precision = max(precision, needed_decimals(mark["close"], series.PRICE_SCALE))
        first_ms = max(start, -(-piece["low_ns"] // 1_000_000))
        piece_end = piece["high_ns"] // 1_000_000 if piece["high_ns"] is not None else None
        quoted = write_quotes(catalog, iid, quote_rows(market, market_day, symbol, terms["price_increment"], first_ms, piece_end,
                                                       end), precision, terms["max_quantity"], size_increment) if job["include_quotes"] else 0
        trades = write_trades(catalog, iid, trade_rows(market, market_day, symbol, first_ms, piece_end, end), precision,
                              size_increment) if job.get("include_trades") else None
        metrics = write_metrics(root, str(iid), metrics_rows(market, market_day, symbol, first_ms, piece_end, end)) \
            if job.get("include_metrics") else None
        counts = {"last": write_bars(catalog, f"{iid}-1-MINUTE-LAST-EXTERNAL", last, MINUTE, precision,
                                     max(size_increment, needed_decimals(last["volume"], series.VOLUME_SCALE))),
                  "mark": write_marks(catalog, iid, mark, MINUTE, mark_precision),
                  "quote": quoted,
                  "funding": write_funding(root, str(iid), piece["funding"]),
                  "instrument_close": 0, "instrument_status": 0}
        for interval, own in klines.inside(venue, cut_low, cut_high).items():  # not counted; a replay streams the declared periods'
            write_bars(catalog, f"{iid}-{klines.PERIODS[interval]}-LAST-EXTERNAL", own, files.KLINE_INTERVALS[interval],
                       precision, max(size_increment, needed_decimals(own["volume"], series.VOLUME_SCALE)))
        if trades is not None:  # only on request, so an export without trades keeps its receipt bytes
            counts["trade"] = trades
        if metrics is not None:  # likewise
            counts["metrics"] = metrics
        if piece["episode"] is not None:
            counts.update(lifecycle.write_lifecycle_events(catalog, piece["episode"], start_ns, end_ns))
        low = max(start, -(-piece["low_ns"] // 1_000_000 // MINUTE) * MINUTE)
        high = min(end, piece["high_ns"] // 1_000_000 // MINUTE * MINUTE) if piece["high_ns"] is not None else end
        held = series.missing_intervals(last["ts_open"], low, high, MINUTE) if low < high else {"missing_count": 0}
        opens = last["ts_open"]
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
    if job.get("include_metrics"):
        receipt["metrics_rule"] = METRICS_RULE
    (path / "export.json").write_text(json.dumps(receipt, indent=1, ensure_ascii=False), encoding="utf-8")
    return receipt


def complete(path: Path) -> dict | None:
    """The receipt of a complete cached export, or None."""
    try:
        found = json.loads((path / "export.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("format") == FORMAT and found.get("pieces") else None


def default_cache() -> Path:
    return Path(tempfile.gettempdir()) / "trade-market-catalog"


ROOT = Path(__file__).resolve().parents[1]
# The exporter's implementation: the market modules an export runs and the dependency lock.
EXPORTER_FILES = ("market/aggtrades.py", "market/coverage.py", "market/export.py", "market/history.py", "market/instrument.py",
                  "market/klines.py", "market/lifecycle.py", "market/quotes.py", "market/series.py", "market/sources.py", "market/store.py", "market/universe.py",
                  "market/files.py", "uv.lock")


def exporter_sha256() -> str:
    """The total hash of the exporter files, each file's SHA-256 sorted by path; part of the cache key."""
    digests = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in EXPORTER_FILES}
    return hashlib.sha256(json.dumps(dict(sorted(digests.items())), sort_keys=True, separators=(",", ":"))
                          .encode()).hexdigest()


# market.export_catalogs

def files_read(market: files.Market, market_day: str, symbols: list[str], end_ms: int, optional: tuple[str, ...]) -> str:
    """The hash of the path, size and modification time of the files an export of `symbols` at `market_day` before
    `end_ms` reads, and the universe months it lists in export.json (every one at the market day): a month filled in later
    changes what a market day holds, and the stat is all this costs. Of bar an
    export reads every file through the market day (contract_history, trade_halts), so those after `end_ms` count too,
    but for the month the market day falls inside: each day's import writes that file again, and it refuses to change a
    row held before (store._import), so no import changes what the market day reads of it."""
    stops = {table: min(files.day_end(table, market_day), end_ms)
             for table in ("instrument", "bar", "funding", "kline", *optional)}
    stops["bar"] = max(stops["bar"], clock.day_ms(clock.ms_day(files.day_end("bar", market_day)).replace(day=1)))
    stops["universe_month"] = files.day_end("universe_month", market_day)  # every member month, whatever the end
    stats = []
    for table, stop in stops.items():
        for entry in files.entries(market, table, symbols, None, stop):
            found = (market.root / entry.relative).stat()
            stats.append((entry.relative, found.st_size, found.st_mtime_ns))
    return hashlib.sha256(json.dumps(stats).encode()).hexdigest()


CPU_LIMIT = Path("/sys/fs/cgroup/cpu.max")
MOST_WORKERS = 4  # an export's processes at most (paper.compare: one for an in-run comparison)


def usable_cpus() -> int:
    """The whole CPUs this process may use, its affinity cut to its cgroup's CPU quota (`docker run --cpus`): an
    export reads with no more processes (at most MOST_WORKERS), each keeping ~0.5 GiB after a bar file (#5028)."""
    count = os.process_cpu_count() or 1
    try:
        quota, period = CPU_LIMIT.read_text().split()
        return count if quota == "max" else min(count, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        return count  # no cgroup v2 limit to read (a workstation's own process)


def export_catalogs(profile: dict, at: str | None, symbols: list[str], start_ns: int, end_ns: int,
                    episodes: dict[str, list[dict]] | None = None, lifecycle_files: dict[str, bytes] | None = None,
                    fresh: bool = False, root: Path | None = None, workers: int | None = None, *,
                    include_quotes: bool = True, include_trades: bool = False, include_metrics: bool = False,
                    split_halts: bool = True) -> dict:
    """market.export_catalogs: each contract's Catalogs and receipt at one market day for [start_ns, end_ns),
    from the cache unless `fresh`; the lifecycle evidence files are copied under lifecycle-evidence/.
    `include_quotes=False` omits unused quote conversion for bars execution; `include_trades` adds every stored
    aggregate trade as a TradeTick and its count, `include_metrics` every visible metrics row and its count (the
    receipt names the visibility rule); `split_halts=False` keeps a contract that halted and traded again whole, as a
    Paper or Live run trades it; all other inputs are unchanged.
    """
    step = MINUTE * 1_000_000
    if type(start_ns) is not int or type(end_ns) is not int or start_ns >= end_ns or start_ns % step or end_ns % step:
        raise refuse("INTERVAL_INVALID", f"export window [{start_ns}, {end_ns}) is not a positive one-minute interval",
                     missing=("start", "end"))
    if not symbols or len(set(symbols)) != len(symbols):
        raise refuse("EMPTY_SYMBOLS", "export needs each contract once", missing=("symbols",))
    for symbol in symbols:  # a name is a directory of the window: never a path
        native_symbol(symbol)
    market = files.open_market(profile, "reader")
    market_day = files.resolve_day(market, at)
    if fresh:
        if root is not None:
            Path(root).mkdir(parents=True, exist_ok=True)
        window = Path(tempfile.mkdtemp(prefix="market-export-", dir=root))
    else:
        key = (f"{start_ns}-{end_ns}-q{int(include_quotes)}{'-t1' if include_trades else ''}"
               f"{'-m1' if include_metrics else ''}{'' if split_halts else '-h0'}-x{exporter_sha256()[:16]}-f")
        key += files_read(market, market_day, symbols, end_ns // 1_000_000, tuple(
            table for table, wanted in (("agg_trade", include_quotes or include_trades),
                                        ("agg_trade_fill", include_quotes or include_trades),
                                        ("metrics", include_metrics)) if wanted))[:16]
        if lifecycle_files:
            key += "-l" + hashlib.sha256(json.dumps({name: hashlib.sha256(data).hexdigest() for name, data in
                                                     sorted(lifecycle_files.items())}).encode()).hexdigest()[:16]
        if episodes:
            key += "-e" + hashlib.sha256(json.dumps(episodes, sort_keys=True, default=str).encode()).hexdigest()[:16]
        window = Path(root or default_cache()) / market_day / key
    receipts: dict[str, dict] = {}
    jobs: list[dict[str, Any]] = []
    for symbol in symbols:
        found = None if fresh else complete(window / symbol)
        if found:
            receipts[symbol] = found
        else:
            jobs.append({"profile": profile, "market_day": market_day, "symbol": symbol, "start_ns": start_ns,
                         "end_ns": end_ns, "path": str(window / symbol), "include_quotes": include_quotes,
                         "include_trades": include_trades, "include_metrics": include_metrics})
    try:
        if jobs:
            missed = [job["symbol"] for job in jobs]
            unlisted = [symbol for symbol in missed if symbol not in (episodes or {})]
            months: dict[str, list] = {symbol: [] for symbol in missed}
            for month, member in universe.months_of(market, market_day):
                if member in months:
                    months[member].append(month)
            for job in jobs:
                job["months"] = months[job["symbol"]]
            # spawn: Linux's default forkserver chmods a socket under TMPDIR, which paper's TMPDIR, a macOS bind
            # mount, refuses (EINVAL, measured).
            with ProcessPoolExecutor(max(1, workers or min(MOST_WORKERS, usable_cpus())), mp_context=multiprocessing.get_context("spawn")) as pool:
                # A contract no bundle lists ends where its stored trades halt at the window's end (unsplit: halt for
                # good, at the market day's end) and, split, is split where they halted and traded again before it.
                end_ms, closes = end_ns // 1_000_000, files.day_end("bar", market_day) + MINUTE
                point = min(end_ms, closes) if split_halts else closes
                halts: dict[str, list[tuple[int, int]]] = {}
                stops: dict[str, int | None] = {}
                # A listed contract's spans its bundle leaves out are derived from the same halts (listed_spans).
                halted = history.trade_halts(market, market_day, missed, pool)
                for symbol in unlisted:
                    spans = halted.get(symbol, [])
                    halts[symbol] = [(stop, up) for stop, up in spans if split_halts and up is not None and up < end_ms]
                    stops[symbol] = next((stop for stop, up in spans
                                          if stop < end_ms and (up is None or up >= point - MINUTE)), None)
                for job in jobs:
                    symbol = job["symbol"]
                    if symbol in (episodes or {}):
                        job["episodes"] = listed_spans(symbol, (episodes or {})[symbol], halted.get(symbol, []))
                        job["cuts"] = history.piece_cuts(job["episodes"])
                    else:
                        job["episodes"], job["cuts"] = trading_spans(symbol, halts.get(symbol, []), stops.get(symbol),
                                                                     start_ns, end_ns)
                # One read of each bar file for every contract (a file holds them all), not one per contract.
                stored = history.contract_history(market, market_day, [job["symbol"] for job in jobs],
                                                  start_ns // 1_000_000, pool)
                for job in jobs:
                    job["history"] = stored[job["symbol"]]
                for receipt in pool.map(export_episode, jobs):
                    receipts[receipt["symbol"]] = receipt
        for name, data in sorted((lifecycle_files or {}).items()):
            target = window / "lifecycle-evidence" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    except BaseException:
        if fresh:  # a failed export leaves no partial directory (a cached one keeps no receipt for the failure)
            shutil.rmtree(window, ignore_errors=True)
        raise
    return {"market_day": market_day, "root": str(window), "exported": len(jobs), "cached": len(symbols) - len(jobs),
            "receipts": {symbol: receipts[symbol] for symbol in symbols}}
