# Trades, metrics and klines' taker buys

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
and arrives at `ts_init`, 10 minutes later, on a whole minute; it is signal
input only. Rows can be missing, one or whole days (the replay's limitations count such days): compute a change from the rows'
`ts_event`, not from their count. Paper and Live read the same rows from REST, of at most 250 contracts. A source that follows
more declares the class constant `METRICS = "1-HOUR"`: one row an hour,
`ts_event` at minute 35 and `ts_init` at minute 55, of up to 700 contracts, so a bar closing on the hour finds
it 25 minutes old. Subscribe in `on_start`. Past those limits Paper and Live refuse the source
(`METRICS_OVER_LIMIT`) and a replay lists it in its limitations; two such runs on one machine exceed
Binance's limit together. A subscription the run does not serve (no
flag) is `METRICS_NOT_SERVED`; report the rows received and the empty ratios read in
`replay_diagnostics`.

A kline's taker buys, quote volume and trade count need the runner argument `--kline-flow`, in either
execution environment, decided and passed like `--execution`. They exist for the periods longer than a minute
that `WARMUP` declares. After `subscribe_bars(bar_type)` the source subscribes with
`subscribe_data(DataType("BinanceBar", metadata={"bar_type": str(bar_type)}))` and reads `data.data` in
`on_data`, right after that kline's `on_bar`: `taker_buy_base_volume` and `taker_buy_quote_volume` (bought by
takers; the rest of `volume` and `quote_volume` was sold by them), `quote_volume` and `count`. For the
warm-up's klines define `on_historical_data(self, data)`: a list, right after `on_historical_bars`.
Signal input only; Paper and Live serve the same rows. Reading them without the flag is
`KLINE_FLOW_NOT_SERVED`; a contract's period not imported to the end of a month it reads is
`KLINE_FLOW_MISSING`. A single kline may
come without them: its `on_bar` runs and no row follows, so match rows to bars by `ts_event` and decide what the
source does then; the result's limitations list them.
