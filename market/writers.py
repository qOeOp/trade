"""Nautilus Catalog writers (`market.write_bars`, `market.write_marks`, `market.write_funding`, `market.write_quotes`,
`market.write_trades`, `market.write_metrics`, `market.write_index_klines`, `market.write_kline_flow`): integer market rows as the engine's native data, exactly, and the price
precision a contract's stored prices need (`price_grid`, `price_precision`)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from engine import index_klines
from market import instrument, lifecycle, schema, series
from market.sources import MINUTE
from shared import clock
from shared.refusals import refuse


NAUTILUS_SCALE = 16  # Nautilus high-precision Catalog decimals: decimal128(38, 16)
CHUNK = 250_000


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
    close, volumes rounded half up to the instrument's `size_precision`: Nautilus's matching engine skips every bar
    whose volume precision differs from its instrument's, so a contract whose history traded finer than today's
    size step would neither fill nor mark (#5613)."""
    price_scale, volume_scale = series.PRICE_SCALE, series.VOLUME_SCALE
    from nautilus_trader.persistence import BarDataWrangler
    ts = (bars["ts_open"].astype(np.int64) + step_ms - 1) * 1_000_000
    if len(ts) > 1 and not np.all(np.diff(ts) > 0):
        raise refuse("SERIES_UNSORTED", f"{bar_type}: bar closes are not strictly increasing", missing=(bar_type,))
    if not all(_exact(bars[name], price_scale, price_precision) for name in ("open", "high", "low", "close")):
        raise refuse("EXPORT_INEXACT", f"{bar_type}: a price is not exact at precision {price_precision}",
                     missing=(bar_type,))
    volume = rounded(bars["volume"], size_precision)
    if not len(ts):
        return 0
    wrangler = BarDataWrangler(bar_type, price_precision, size_precision)
    instrument_id = bar_type.rsplit("-", 4)[0]
    written = 0
    for offset in range(0, len(ts), CHUNK):
        part = slice(offset, offset + CHUNK)
        stamps = pa.array(ts[part], pa.int64()).cast(pa.timestamp("ns", "UTC"))
        table = pa.table({**{name: nautilus_decimal(bars[name][part], price_scale) for name in ("open", "high", "low", "close")},
                          "volume": nautilus_decimal(volume[part], volume_scale),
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


def rounded(volume: np.ndarray, size_precision: int) -> np.ndarray:
    """Integer volumes at series.VOLUME_SCALE rounded half up to the instrument's `size_precision`."""
    volume = volume.astype(np.int64)
    if size_precision < series.VOLUME_SCALE:
        quantum = 10 ** (series.VOLUME_SCALE - size_precision)
        volume = (volume + quantum // 2) // quantum * quantum
    return volume


def write_kline_flow(root: Path, bar_type: str, bars: dict[str, np.ndarray], flow: pa.Table | None, step_ms: int,
                     price_precision: int, size_precision: int) -> int:
    """market.write_kline_flow: one Nautilus BinanceBar per kline of `bars` whose row `flow` (kline_flow.stored) holds,
    beside its bar's directory under data/binance_bars/ and named as its file is: the bar's values as write_bars gives
    them, its taker buy volume rounded as its volume. A kline without a row gets none: the runner lists or
    refuses it (engine.load.require_flow)."""
    if flow is None or not len(bars["ts_open"]):
        return 0
    opens, held = bars["ts_open"], flow.column("ts_open").to_numpy()
    keep = np.isin(held, opens)
    flow, held = flow.filter(pa.array(keep)).combine_chunks(), held[keep]
    at = np.searchsorted(opens, held)
    stamps = pa.array((held + step_ms - 1) * 1_000_000, pa.int64()).cast(pa.timestamp("ns", "UTC"))
    decimal = pa.decimal128(38, NAUTILUS_SCALE)
    columns = {**{name: nautilus_decimal(bars[name][at], series.PRICE_SCALE) for name in ("open", "high", "low", "close")},
               "volume": nautilus_decimal(rounded(bars["volume"][at], size_precision), series.VOLUME_SCALE),
               "quote_volume": pc.cast(flow["quote_volume"], decimal), "count": pc.cast(flow["count"], pa.uint64()),
               "taker_buy_base_volume": nautilus_decimal(rounded(flow["taker_buy_volume"].to_numpy(), size_precision),
                                                         series.VOLUME_SCALE),
               "taker_buy_quote_volume": pc.cast(flow["taker_buy_quote_volume"], decimal), "ts_event": stamps, "ts_init": stamps}
    table = pa.table(columns, schema=pa.schema(
        [pa.field(name, column.type, name in ("open", "high", "low", "close", "volume")) for name, column in columns.items()],
        metadata={"bar_type": bar_type, "instrument_id": bar_type.rsplit("-", 4)[0],
                  "price_precision": str(price_precision), "size_precision": str(size_precision)}))
    directory = Path(root) / "data" / "binance_bars" / quote(bar_type, safe="")
    for offset in range(0, table.num_rows, CHUNK):
        part = table.slice(offset, CHUNK)
        directory.mkdir(parents=True, exist_ok=True)
        first, last = (int(part["ts_init"][index].value) for index in (0, -1))
        pq.write_table(part, directory / lifecycle.file_name(first, last), compression="snappy")
    return table.num_rows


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
    scale = schema.TRADE_SCALE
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


def write_trades(catalog, instrument_id, rows, price_precision: int, size_precision: int) -> int:
    """market.write_trades: one TradeTick per stored aggregate trade (`rows` yields (ts_ms, agg_trade_id, price,
    quantity, is_buyer_maker) integer batches in time order): the price and quantity exact at the instrument's
    precisions, the aggressor SELL when the buyer made the market (else BUY), the aggregate trade ID as the trade ID;
    a fill row (agg_trade_fill: a raw trade, its ID given negated) has `t` and its raw trade ID, which no aggregate
    trade ID can be. A file never straddles a millisecond or a UTC month."""
    from nautilus_trader.model import AggressorSide, Price, Quantity, TradeId, TradeTick
    factor = 10 ** (NAUTILUS_SCALE - schema.TRADE_SCALE)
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
        if not (_exact(block[:, 2], schema.TRADE_SCALE, price_precision)
                and _exact(block[:, 3], schema.TRADE_SCALE, size_precision)):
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


# Open interest and long/short ratios (market/metrics.py): a row stamped create_time is REST's row of that timestamp and
# reaches a strategy 10 minutes later. Binance has stamped archives with the start of a row's five minutes (its values are
# those at create_time + 5 min) as well as, today, with their end, and rewrites old files without saying so (#6272,
# binance/binance-public-data#491): one rule for both is never early, REST having published a row at most 183 s after the
# instant it describes. A whole minute, so an order a row prompts in the bar environment fills at the close of the bar
# that ends there, not at a price older than the decision. Its values are the ones REST shows, which Paper and Live
# read (engine.metrics; docs/plans/binance-metrics-rest-parity.zh.md): open interest as stored, the ratios at REST's 4
# decimals, each account ratio the quotient of its long and short shares, each share rounded to 4 decimals first; a row
# with an open interest of 0, which REST does not give, is not exported (market.export.metrics_rows).
METRICS_RULE = "binance-metrics-visible-v3"
METRICS_VISIBLE_MS = 10 * MINUTE  # ts_init less ts_event, the create_time
METRICS_GROUP = 8_640  # rows, about a month: the runner reads every contract's file side by side, a row group held each
RATIO_PLACES = Decimal("0.0001")
ARCHIVE_HALF = Decimal("5E-9")  # how far the archive's 8-decimal account ratio may be from Binance's own
ACCOUNT_RATIOS = ("count_toptrader_long_short_ratio", "count_long_short_ratio")


def shown_ratio(name: str, ratio: Decimal | None) -> Decimal | None:
    """The long/short ratio `name` as Binance's REST shows the archive's `ratio` (None stays None): half-up to 4
    decimals, an account ratio as round(long) / round(short) with long = ratio / (1 + ratio) and short = 1 / (1 +
    ratio), each of the ratio within ARCHIVE_HALF that makes it largest: a share at exactly half a unit of the 4th, which REST
    rounds up, comes a hair below it from the archive's 8 decimals. The archive's position ratio has 6 decimals, so one at exactly half a unit of the 4th (about 1 in 90 rows)
    is a tie REST may have resolved either way. An account ratio above 19999 rounds short to 0.0000, a quotient
    REST cannot show: None."""
    if ratio is None:
        return None
    if name not in ACCOUNT_RATIOS:
        return ratio.quantize(RATIO_PLACES, ROUND_HALF_UP)
    with localcontext() as context:
        context.prec = 60
        long = (1 - 1 / (1 + ratio + ARCHIVE_HALF)).quantize(RATIO_PLACES, ROUND_HALF_UP)
        short = (1 / (1 + ratio - ARCHIVE_HALF)).quantize(RATIO_PLACES, ROUND_HALF_UP)
        return (long / short).quantize(RATIO_PLACES, ROUND_HALF_UP) if short else None


def write_metrics(root: Path, instrument_id: str, rows: list[tuple], months: Sequence[date]) -> int:
    """market.write_metrics: one file of the rows under data/metrics/<instrument>/ (named by its first and last
    ts_init), ts_event and ts_init in nanoseconds by the visibility rule and the values as REST shows them (shown_ratio;
    a ratio the archive left empty stays null); the runner streams each row as custom data. Its metadata names the `months`
    the market has imported, rows or none (engine.load.months_missing): without a row the file is named by their bounds."""
    values = {name: pa.array([row[index] if index == 1 else shown_ratio(name, row[index]) for row in rows], pa.decimal128(38, 16))
              for index, name in enumerate(schema.METRICS_VALUES, start=1)}
    return write_rows(root, "metrics", instrument_id, np.array([row[0] for row in rows], dtype=np.int64), values, months,
                      METRICS_VISIBLE_MS, {"type_name": "Metrics", "rule": METRICS_RULE})


def write_rows(root: Path, kind: str, instrument_id: str, stamps: np.ndarray, values: dict[str, pa.Array], months: Sequence[date],
               visible_ms: int, named: dict[str, str], filed_ms: int = 0) -> int:
    """One file under data/`kind`/<instrument>/ of the rows stamped `stamps` (ms), delivered `visible_ms` later, holding
    `values`; its metadata, `named` and the `months` imported, by the time a row is filed under, `filed_ms` before its stamp."""
    if len(stamps) > 1 and not np.all(np.diff(stamps) > 0):
        raise refuse("SERIES_UNSORTED", f"{instrument_id}: {kind} times are not strictly increasing", missing=(instrument_id,))
    if not len(stamps) and not months:
        return 0
    table = pa.table({"ts_event": pa.array(stamps * 1_000_000, pa.int64()),
                      "ts_init": pa.array((stamps + visible_ms) * 1_000_000, pa.int64()), **values}).replace_schema_metadata(
        {"type_name": named["type_name"], "instrument_id": instrument_id, "rule": named["rule"],
         "months": ",".join(f"{month:%Y-%m}" for month in months)})
    first, last = (stamps[0], stamps[-1]) if len(stamps) else (
        clock.day_ms(months[0]) + filed_ms, clock.day_ms(clock.next_month(months[-1])) - 5 * MINUTE + filed_ms)
    directory = Path(root) / "data" / kind / instrument_id
    directory.mkdir(parents=True, exist_ok=True)
    name = lifecycle.file_name(*((int(at) + visible_ms) * 1_000_000 for at in (first, last)))
    pq.write_table(table, directory / name, compression="snappy", row_group_size=METRICS_GROUP)
    return len(stamps)


INDEX_RULE = "binance-index-kline-visible-v1"  # a close reaches a strategy engine.index_klines.VISIBLE_NS after it


def write_index_klines(root: Path, name: str, instrument_id: str, opens: np.ndarray, closes: np.ndarray, months: Sequence[date]) -> int:
    """market.write_index_klines: the closes (integers at index_klines.SCALE, by the open in ms) of one of index_klines.SERIES,
    ts_event the close; the runner streams each as custom data."""
    words = np.empty((len(closes), 2), np.int64)
    words[:, 0], words[:, 1] = closes, closes >> 63
    exact = pa.Array.from_buffers(pa.decimal128(38, index_klines.SCALE), len(closes), [None, pa.py_buffer(words.tobytes())])
    return write_rows(root, name, instrument_id, opens + index_klines.STEP_NS // 1_000_000, {"close": exact}, months,
                      index_klines.VISIBLE_NS // 1_000_000, {"type_name": index_klines.SERIES[name].type_name, "rule": INDEX_RULE},
                      index_klines.STEP_NS // 1_000_000)
