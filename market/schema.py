"""The market's tables (`market.schema.TABLES`): each table's columns, primary key, time column and file layout, and the
rules every row of a data file keeps (`check_rows`), checked as `market.files.write_file` writes it."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from market.sources import DAY
from shared.refusals import refuse


STRING, INT = pa.string(), pa.int64()


@dataclass(frozen=True)
class Table:
    schema: pa.Schema
    key: tuple[str, ...]
    time: str  # the column a file's [start_ms, end_ms) and read filters refer to
    layout: str = "month"  # month: one file a month; pool: one a month, each contract its own row group; contract: one a contract and month; single: one file
    none: bool = False  # a pool table's file also names the contracts asked for that no source gives a row of (files.NONE)


def _schema(*columns) -> pa.Schema:
    return pa.schema([pa.field(name, kind, nullable=nullable) for name, kind, nullable in columns])


# Each table's columns (integers at series.PRICE_SCALE and VOLUME_SCALE), primary key and time column.
INSTRUMENT = Table(_schema(
    ("symbol", STRING, False), ("observed_at", INT, False), ("terms_source", STRING, False),
    ("price_increment", STRING, False), ("size_increment", STRING, False), ("min_quantity", STRING, True),
    ("max_quantity", STRING, True), ("max_market_quantity", STRING, True), ("min_notional", STRING, True),
    ("min_price", STRING, True), ("max_price", STRING, True), ("classification", STRING, True)),
    ("symbol", "observed_at"), "observed_at", "single")
BAR = Table(_schema(
    ("symbol", STRING, False), ("price_type", STRING, False), ("ts_open", INT, False), ("open", INT, False),
    ("high", INT, False), ("low", INT, False), ("close", INT, False), ("volume", INT, False)),
    ("symbol", "price_type", "ts_open"), "ts_open")
# Binance's own LAST klines of the intervals longer than a minute (market.klines).
KLINE = Table(_schema(
    ("symbol", STRING, False), ("interval", STRING, False), ("ts_open", INT, False), ("open", INT, False),
    ("high", INT, False), ("low", INT, False), ("close", INT, False), ("volume", INT, False)),
    ("symbol", "interval", "ts_open"), "ts_open", "pool")
# What Binance gives of each stored kline besides its prices and volume, one row a kline row (market.klines): its trades,
# quote volume, and the base and quote volume of its taker buys.
KLINE_FLOW = Table(_schema(
    ("symbol", STRING, False), ("interval", STRING, False), ("ts_open", INT, False), ("count", INT, False),
    ("quote_volume", pa.decimal128(38, 8), False), ("taker_buy_volume", INT, False),
    ("taker_buy_quote_volume", pa.decimal128(38, 8), False)),
    ("symbol", "interval", "ts_open"), "ts_open", "pool")
KLINE_INTERVALS = {"3m": 180_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1h": 3_600_000, "2h": 7_200_000,
                   "4h": 14_400_000, "6h": 21_600_000, "8h": 28_800_000, "12h": 43_200_000, "1d": 86_400_000}
FUNDING = Table(_schema(
    ("symbol", STRING, False), ("funding_time", INT, False), ("rate", pa.decimal128(20, 10), False)),
    ("symbol", "funding_time"), "funding_time")
UNIVERSE_MONTH = Table(_schema(
    ("universe_rule", STRING, False), ("month", pa.date32(), False), ("symbol", STRING, False)),
    ("universe_rule", "month", "symbol"), "month")
AGG_TRADE = Table(_schema(
    ("symbol", STRING, False), ("transact_time", INT, False), ("agg_trade_id", INT, False), ("price", INT, False),
    ("quantity", INT, False), ("first_trade_id", INT, False), ("last_trade_id", INT, False),
    ("is_buyer_maker", pa.bool_(), False)), ("symbol", "transact_time", "agg_trade_id"), "transact_time", "contract")
# The raw trades of Binance's trades archive that fill an exchange-level break in a day's aggTrades (market.gapfill):
# kept only where the day's agg_trade rows break, placed before that month's agg_trade file.
AGG_TRADE_FILL = Table(_schema(
    ("symbol", STRING, False), ("transact_time", INT, False), ("trade_id", INT, False), ("price", INT, False),
    ("quantity", INT, False), ("is_buyer_maker", pa.bool_(), False)), ("symbol", "transact_time", "trade_id"),
    "transact_time", "contract")
METRICS = Table(_schema(
    ("symbol", STRING, False), ("create_time", INT, False), ("sum_open_interest", pa.decimal128(38, 16), False),
    ("count_toptrader_long_short_ratio", pa.decimal128(38, 16), True),
    ("sum_toptrader_long_short_ratio", pa.decimal128(38, 16), True),
    ("count_long_short_ratio", pa.decimal128(38, 16), True)), ("symbol", "create_time"), "create_time", "pool", none=True)
METRICS_VALUES = tuple(METRICS.schema.names[2:])  # sum_open_interest, then the three long/short ratios
# The close of each of Binance's 5-minute premium index klines, of either sign, and of its index price klines, x 10^8
# (market.index_klines).
INDEX_KLINE = Table(_schema(("symbol", STRING, False), ("ts_open", INT, False), ("close", INT, False)),
                    ("symbol", "ts_open"), "ts_open", "pool", none=True)
TRADE_SCALE = 8  # agg_trade and agg_trade_fill price and quantity, and the quotes inferred from them at use: integers x 10^8

# The tables this code reads and writes; a table with no file reads as empty.
TABLES = {"instrument": INSTRUMENT, "bar": BAR, "funding": FUNDING, "universe_month": UNIVERSE_MONTH,
          "agg_trade": AGG_TRADE, "agg_trade_fill": AGG_TRADE_FILL, "metrics": METRICS, "kline": KLINE,
          "kline_flow": KLINE_FLOW, "premium_index": INDEX_KLINE, "index_price": INDEX_KLINE}


def _zero(kind):
    return pa.scalar(Decimal(0), kind)


def row_rules(table: str, batch: pa.RecordBatch) -> list[tuple[str, pa.Array]]:
    """The row rules every data file keeps, as (rule, rows that keep it); a null keeps a rule."""
    c = batch.column
    if table == "instrument":
        return [("terms_source = exchange_info", pc.equal(c("terms_source"), "exchange_info")),
                ("classification is not null", pc.is_valid(c("classification")))]
    if table == "bar":
        low, high, open_, close, volume = (c(name) for name in ("low", "high", "open", "close", "volume"))
        ordered = pc.and_(pc.and_(pc.greater(low, 0), pc.less_equal(low, open_)), pc.less_equal(low, close))
        ordered = pc.and_(pc.and_(ordered, pc.greater_equal(high, open_)), pc.greater_equal(high, close))
        return [("price_type in (LAST, MARK)", pc.is_in(c("price_type"), pa.array(["LAST", "MARK"]))),
                ("low > 0 and low <= open, close <= high", ordered),
                ("volume >= 0", pc.greater_equal(volume, 0)),
                ("price_type = LAST or volume = 0", pc.or_(pc.equal(c("price_type"), "LAST"), pc.equal(volume, 0)))]
    if table in ("kline", "kline_flow"):
        steps = np.array([KLINE_INTERVALS.get(name, 0) for name in c("interval").to_pylist()], np.int64)
        opens = c("ts_open").to_numpy(zero_copy_only=False)
        grid = [(f"interval in ({', '.join(KLINE_INTERVALS)})", pa.array(steps > 0)),
                ("ts_open on its interval's grid", pa.array(opens % np.where(steps > 0, steps, 1) == 0))]
        if table == "kline_flow":
            quote, taker = c("quote_volume"), c("taker_buy_quote_volume")
            return [*grid, ("count >= 0", pc.greater_equal(c("count"), 0)),
                    ("taker_buy_volume >= 0", pc.greater_equal(c("taker_buy_volume"), 0)),
                    ("0 <= taker_buy_quote_volume <= quote_volume",
                     pc.and_(pc.greater_equal(taker, _zero(taker.type)), pc.less_equal(taker, quote)))]
        low, high, open_, close, volume = (c(name) for name in ("low", "high", "open", "close", "volume"))
        ordered = pc.and_(pc.and_(pc.greater(low, 0), pc.less_equal(low, open_)), pc.less_equal(low, close))
        ordered = pc.and_(pc.and_(ordered, pc.greater_equal(high, open_)), pc.greater_equal(high, close))
        return [*grid,
                ("low > 0 and low <= open, close <= high", ordered),
                ("volume >= 0", pc.greater_equal(volume, 0))]
    if table == "funding":
        rate = c("rate")
        return [("-1 < rate < 1", pc.and_(pc.greater(rate, pa.scalar(Decimal(-1), rate.type)),
                                          pc.less(rate, pa.scalar(Decimal(1), rate.type))))]
    if table == "universe_month":
        return [("month is a month start", pc.equal(pc.day(c("month")), 1))]
    if table in ("premium_index", "index_price"):
        return [("ts_open on a 5-minute grid", pa.array(c("ts_open").to_numpy(zero_copy_only=False) % 300_000 == 0)),
                *([("close > 0", pc.greater(c("close"), 0))] if table == "index_price" else [])]
    if table == "metrics":
        times = c("create_time").to_numpy(zero_copy_only=False)
        return [("create_time on a 5-minute grid", pa.array(times % 300_000 == 0)),
                *((f"{name} >= 0", pc.fill_null(pc.greater_equal(c(name), _zero(c(name).type)), True))
                  for name in METRICS_VALUES)]
    return []


def time_values(table: Table, column: pa.Array) -> pa.Array:
    if table.schema.field(table.time).type == pa.date32():
        return pc.multiply(pc.cast(pc.cast(column, pa.int32()), INT), DAY)
    return column


def first_out_of_order(previous: pa.RecordBatch | None, batch: pa.RecordBatch, key: tuple[str, ...]) -> int | None:
    """The index in batch of the first row whose key is not above the row before it, None when all ascend."""
    rows = batch.select(list(key))
    if previous is not None:
        rows = pa.Table.from_batches([previous.select(list(key)).slice(previous.num_rows - 1), rows]).combine_chunks()
        rows = rows.to_batches()[0]
    if rows.num_rows < 2:
        return None
    above = None
    for name in reversed(key):
        before, after = rows.column(name).slice(0, rows.num_rows - 1), rows.column(name).slice(1)
        step = pc.less(before, after)
        above = step if above is None else pc.or_(step, pc.and_(pc.equal(before, after), above))
    bad = pc.index(above, False).as_py()
    if bad < 0:
        return None
    # above[i] compares rows i and i + 1; row 0 is the previous batch's last row when there is one.
    return bad + 1 if previous is None else bad


def check_rows(table: str, definition: Table, batch: pa.RecordBatch, symbol: str | None, start_ms: int,
           end_ms: int) -> None:
    def fail(rule: str, rows: pa.Array) -> None:
        index = pc.index(rows, False).as_py()
        key = {name: batch.column(name)[index].as_py() for name in definition.key}
        raise refuse("CHECK_FAILED", f"{table} row {key} breaks {rule}", missing=(table,))

    for name in definition.schema.names:
        if not definition.schema.field(name).nullable and batch.column(name).null_count:
            fail(f"{name} is not null", pc.is_valid(batch.column(name)))
    times = time_values(definition, batch.column(definition.time))
    inside = pc.and_(pc.greater_equal(times, start_ms), pc.less(times, end_ms))
    if not pc.all(inside).as_py():
        fail(f"{definition.time} within [{start_ms}, {end_ms})", inside)
    if symbol is not None and "symbol" in definition.schema.names:
        same = pc.equal(batch.column("symbol"), symbol)
        if not pc.all(same).as_py():
            fail(f"symbol = {symbol}", same)
    for rule, kept in row_rules(table, batch):
        if not pc.all(pc.fill_null(kept, True)).as_py():
            fail(rule, pc.fill_null(kept, True))
