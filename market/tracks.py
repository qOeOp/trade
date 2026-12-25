"""What a replay streams of its contracts besides bars, marks, funding and klines, each named as an export receipt counts
it (`counts`): the one list that the runner's arguments, the export, the recorded inputs and the months a replay
requires are read from."""

from __future__ import annotations

from engine.index_klines import SERIES


# Each track's contract tables, the files its export reads; the first is the one a replay requires in every UTC month
# it trades (engine: QUOTES_MISSING, TRADES_MISSING and the like). Quotes are inferred from the trades at use.
TRACKS = {"quote": ("agg_trade", "agg_trade_fill"), "trade": ("agg_trade", "agg_trade_fill"), "metrics": ("metrics",),
          "kline_flow": ("kline_flow",), **{name: (name,) for name in SERIES}}
TICKS = frozenset({"quote", "trade"})  # one event a trade: the replay holds its busiest day whole
# The runner argument that streams a track. Quotes come with --execution quotes, and --trade-ticks is the entry's own.
FLAGS = {name: "--" + name.replace("_", "-") for name in TRACKS if name not in TICKS}
