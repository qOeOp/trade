# Trades and metrics

Trade-level inputs (trade imbalance, trade VWAP) need the runner argument `--trade-ticks`, only with
`--execution quotes`, decided and passed like `--execution`; the pinned market day must hold trades for
every month of the trading window (`market_coverage`, `trades`). The source subscribes with
`subscribe_data(DataType("TradeTick", metadata={"instrument_id": str(instrument_id)}))` and reads the
tick as `data.data` in `on_data`. Trades are signal input only: they match no order and move no book.
A trade subscription the run does not serve (no flag, native `subscribe_trades`, paper trading) is
`TRADES_NOT_SERVED`; report the number of trades received in `replay_diagnostics`.

Open interest and long/short ratios need the runner argument `--metrics`, in either execution
environment, decided and passed like `--execution`; the pinned market day must hold them for every
month of the trading window (`market_coverage`, `metrics`). The source subscribes with
`subscribe_data(DataType("Metrics", metadata={"instrument_id": str(instrument_id)}))` and reads
`data.data` in `on_data`: `sum_open_interest` (base asset) and the three ratios as `Decimal`, a ratio
the archive left empty as `None`, at the 4 decimals Binance's REST shows. Each row describes `ts_event`
and arrives at `ts_init`, 10 minutes after the archive's `create_time`, on a whole minute; it is signal
input only. Paper and Live read the same rows from REST. A subscription the run does not serve (no
flag) is `METRICS_NOT_SERVED`; report the rows received and the empty ratios read in
`replay_diagnostics`.
