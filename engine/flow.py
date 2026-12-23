"""What Binance gives with a kline besides its bar (docs/plans/kline-taker-flow-20261224.zh.md): its quote volume, trade
count and taker buys, which reach a source as Nautilus's own BinanceBar in CustomData, the type rc7's Binance client
sends after every kline. The three modes hand the same rows: a replay from its export (market.write_flow), Paper and
Live from the client, their warm-ups from the kline rows they read anyway (engine.klines).
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote

from nautilus_trader.adapters.binance import (  # type: ignore[attr-defined]  # absent from rc7's stubs
    BinanceBar, binance_bar_from_arrow_record_batch_bytes)
from nautilus_trader.model import CustomData, DataType

KIND = "BinanceBar"
DIRECTORY = "binance_bars"  # under the export's data/, one directory a bar type, as its bars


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
