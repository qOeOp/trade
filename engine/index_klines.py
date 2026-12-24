"""Binance's 5-minute index klines a run hands a source as custom data, only their close: SERIES registers what differs between
them, and the import, the export, the runner, the REST reads of Paper and Live and the comparison read it from here
(docs/plans/premium-index-20261224.zh.md). In the replay image; Nautilus is imported only where a row is built.

A close reaches a source VISIBLE_NS after it in all three modes. ts_event is the close itself, a whole 5 minutes; one that
closes at the instant an instance starts lies before it, as the bar closing then does, and is not handed over."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nautilus_trader.model import DataType, InstrumentId


@dataclass(frozen=True)
class Series:
    name: str  # its market table, its count in an export receipt and its rows in a run's records
    path: str  # its archives' folder and its REST endpoint
    parameter: str  # what the endpoint calls the contract
    signed: bool  # whether a close may be 0 or below; else one that is, is no close

    @property
    def type_name(self) -> str:
        """The custom data type a source subscribes to."""
        return self.name.title().replace("_", "")

    @property
    def flag(self) -> str:
        """The runner argument that streams it in a replay."""
        return "--" + self.name.replace("_", "-")

    @property
    def missing(self) -> str:
        return f"{self.name.upper()}_MISSING"

    @property
    def not_served(self) -> str:
        return f"{self.name.upper()}_NOT_SERVED"

    @property
    def words(self) -> str:
        return self.name.replace("_", " ")


SERIES = {item.name: item for item in (
    Series("premium_index", "premiumIndexKlines", "symbol", True), Series("index_price", "indexPriceKlines", "pair", False))}
TYPES = {item.type_name: item for item in SERIES.values()}
INTERVAL = "5m"
STEP_NS = 300_000_000_000
SCALE = 8  # the most decimals Binance has given (2020-02 to 2026-11)
VISIBLE_NS = 300_000_000_000  # ts_init less ts_event, the close


@dataclass(frozen=True)
class IndexClose:
    """The payload of a SERIES row; which series it is of, its CustomData's data_type.type_name says."""

    instrument_id: InstrumentId
    close: Decimal
    ts_event: int
    ts_init: int


def data_type(series: Series, instrument_id) -> DataType:
    """DataType("PremiumIndex", metadata={"instrument_id": ...}): what a source subscribes to with subscribe_data."""
    from nautilus_trader.model import DataType
    return DataType(series.type_name, metadata={"instrument_id": str(instrument_id)})


def custom(series: Series, instrument_id, close: Decimal, ts_event: int):
    from nautilus_trader.model import CustomData, InstrumentId
    return CustomData(data_type(series, instrument_id), IndexClose(InstrumentId.from_str(str(instrument_id)), close, ts_event,
                                                                   ts_event + VISIBLE_NS))


def events(series: Series, instrument_id, files: list[str]):
    """The exported rows of `files` (one contract's, in time order), lazily."""
    import pyarrow.parquet as parquet
    from nautilus_trader.model import CustomData
    kind = data_type(series, instrument_id)
    for path in files:
        for batch in parquet.ParquetFile(path).iter_batches(batch_size=288, columns=["ts_event", "close"]):
            for ts_event, close in zip(*(column.to_pylist() for column in batch.columns), strict=True):
                yield CustomData(kind, IndexClose(instrument_id, close, ts_event, ts_event + VISIBLE_NS))
