"""The kinds of data a replay streams besides bars, MARK, funding and lifecycle events, a row a kind (quotes go to
the venue, the others to its sources): what the runner's arguments, the receipts' counts, the required months and the
refused subscriptions are read from. market.tracks holds the tables an export reads for each."""

from __future__ import annotations

from typing import NamedTuple

from engine.index_klines import SERIES, STEP_NS, VISIBLE_NS


class Track(NamedTuple):
    name: str  # its count in an export receipt
    type_name: str  # its events' type
    directory: str  # under the export's data/
    code: str  # of its refusals <code>_MISSING and <code>_NOT_SERVED
    flag: str | None = None  # the runner argument that requires it; the environment does quotes, the receipt trades
    words: str = ""
    # kept by contract month: ts_event less the time a row is filed under (a kline's open), and ts_init less that time
    filed: tuple[int, int] | None = None


TRACKS = {track.name: track for track in (
    Track("quote", "QuoteTick", "quotes", "QUOTES"),
    Track("trade", "TradeTick", "trades", "TRADES"),
    Track("metrics", "Metrics", "metrics", "METRICS", "--metrics", "open interest or long/short ratios",
          (0, 600_000_000_000)),  # visible after 10 minutes, the export's metrics_rule (market.export)
    Track("kline_flow", "BinanceBar", "binance_bars", "KLINE_FLOW", "--kline-flow"),
    *(Track(name, series.type_name, name, name.upper(), "--" + name.replace("_", "-"), series.words,
            (STEP_NS, STEP_NS + VISIBLE_NS)) for name, series in SERIES.items()))}
FLAGS = {name: track.flag for name, track in TRACKS.items() if track.flag}
