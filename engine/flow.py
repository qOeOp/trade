"""What Binance gives with a kline besides its bar (docs/plans/kline-taker-flow-20261224.zh.md): its quote volume, trade
count and taker buys, which reach a source as Nautilus's own BinanceBar in CustomData, the type rc7's Binance client
sends after every kline. The three modes hand the same rows: a replay from its export (market.write_flow), Paper and
Live from the client, their warm-ups from the kline rows they read anyway (engine.klines).
"""
from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

from nautilus_trader.adapters.binance import (  # type: ignore[attr-defined]  # absent from rc7's stubs
    BinanceBar, binance_bar_from_arrow_record_batch_bytes)
from nautilus_trader.model import CustomData, DataType

from engine.config import MINUTE_NS
from engine.tracks import TRACKS

KIND = TRACKS["kline_flow"].type_name
DIRECTORY = TRACKS["kline_flow"].directory  # under the export's data/, one directory a bar type, as its bars
WEIGHT = 4  # a row held for the stream takes the memory of about this many bars (1,760 against 550 bytes, measured)
ROWS: dict[str, dict] = {}  # a replay's: instrument ID -> the export row its warm-up reads from (engine.run.replay)


def data_type(bar_type) -> DataType:
    """The type the client sends a kline's row as; a source names it by its bar type alone:
    subscribe_data(DataType("BinanceBar", metadata={"bar_type": str(bar_type)}))."""
    name = str(bar_type)
    return DataType(KIND, metadata={"bar_type": name, "instrument_id": name.rsplit("-", 4)[0]}, identifier=name)


def is_flow(data) -> bool:
    return type(getattr(data, "data", None)) is BinanceBar


def files(row: dict, bar_type) -> list[Path]:
    """The export's files of one bar type's rows, in time order."""
    root, name = Path(row["catalog_path"]) / "data" / DIRECTORY, str(bar_type)
    return [path for path in sorted(root.glob("*/*.parquet")) if unquote(path.parent.name) == name]


def read(path, bar_type, first: int, last: int) -> list[CustomData]:
    """The rows of one file with ts_init in [first, last], as a source gets them."""
    import pyarrow as pa
    import pyarrow.compute as compute
    import pyarrow.parquet as parquet
    stamp = pa.timestamp("ns", "UTC")
    low, high = (pa.scalar(at, stamp) for at in (first, last))
    table = parquet.read_table(path, filters=(compute.field("ts_init") >= low) & (compute.field("ts_init") <= high),
                               partitioning=None)
    if not table.num_rows:
        return []
    sink = pa.BufferOutputStream()
    with pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    kind = data_type(bar_type)
    return [CustomData(kind, found) for found in binance_bar_from_arrow_record_batch_bytes(sink.getvalue().to_pybytes())]


def history(row: dict, bar_type, first: int, last: int) -> list[CustomData]:
    return [data for path in files(row, bar_type) for data in read(path, bar_type, first, last)]


def replayed(source, served: set[str], bar_type, first: int, last: int) -> list[CustomData] | None:
    """The rows of a declared history's klines in a replay, from its export; the run stops when it streams none."""
    iid = str(bar_type.instrument_id)
    if iid not in served:
        source._warming_stop("KLINE_FLOW_NOT_SERVED", f"{iid}: the source reads its warm-up klines' trades and taker buys "
                                                      "(on_historical_data), which this run does not stream")
        return None
    return history(ROWS[iid], bar_type, first, last)


def sources(row: dict, orders: dict, bounds) -> Iterator[tuple]:
    """(order, bar type, path, first and last ts_init, its rows' weight in bars a nanosecond) of every file a replay streams for the bar types
    of `orders` {bar type: its place in the stream}, where the export's receipt counts them (--kline-flow)."""
    import pyarrow.parquet as parquet
    for bar_type, order in orders.items() if "kline_flow" in row["counts"] else ():
        for path in map(str, files(row, bar_type)):
            if (held := bounds(path)) is not None:
                rows = parquet.ParquetFile(path).metadata.num_rows
                yield order, bar_type, path, *held, WEIGHT * rows / max(held[1] - held[0], MINUTE_NS)


def stamps(row: dict, bar_type, first: int, last: int) -> list[int]:
    """The ts_event of the exported rows of one bar type in [first, last], ascending."""
    import numpy as np
    import pyarrow.parquet as parquet
    parts = [parquet.read_table(path, columns=["ts_event"], partitioning=None)["ts_event"].to_numpy().astype(np.int64)
             for path in files(row, bar_type)]
    found = np.concatenate(parts) if parts else np.empty(0, np.int64)
    return found[(found >= first) & (found <= last)].tolist()


def of_kline(bar, row: list) -> CustomData:
    """The row of a REST kline (engine.klines.rows) whose bar is `bar`, its taker buys at the bar's size precision."""
    return CustomData(data_type(bar.bar_type), BinanceBar.from_dict({
        **bar.to_dict(), "type": KIND, "quote_volume": str(row[7]), "count": int(row[8]),
        "taker_buy_base_volume": f"{Decimal(row[9]):.{bar.volume.precision}f}", "taker_buy_quote_volume": str(row[10])}))
