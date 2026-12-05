- A trade export (`include_trades`) whose stored aggregate trades go backwards in time, which only a damaged
  `agg_trade` file can hold, is refused `TRADES_UNSORTED` naming the contract, as quotes are refused
  `QUOTES_UNSORTED`, instead of failing with Nautilus's uncatalogued `OSError` (#4152).
