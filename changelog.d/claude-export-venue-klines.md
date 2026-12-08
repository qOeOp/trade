- Replay (feature): a declared WARMUP history of a longer period is Binance's own klines of that period, which the
  export writes for every interval the market holds (`{id}-{P}-LAST-EXTERNAL`) from the contract's start, instead of
  daily bars the export derived from the minutes and other periods the runner derived from the window's minutes. A
  history of a longer period no longer waits for `--start`, so an instance may start earlier than before, and a daily
  history's volume is Binance's own. A declared period the market does not hold is `KLINE_INTERVAL_NOT_HELD`, naming
  the `market import-klines` to run. The export receipt no longer counts `daily` bars. `market bars --timeframe`
  reads any stored kline interval (3m to 1d) instead of derived daily bars. Inside the window the subscription is
  unchanged: the engine still aggregates the minutes (docs/plans/venue-klines-20261208.zh.md, step 3). A contract
  whose export holds no kline of a declared period (listed or resumed less than a period before the end) gets a
  limitation as before. Upgrade: a market holds no klines until `market follow` imports the prepared intervals (15m
  to 1d) for every bar month, oldest first (measured about 4 to 5 hours for a full market); until then the IDE's
  daily chart and a replay declaring one of those periods refuse `KLINE_INTERVAL_NOT_HELD`.
