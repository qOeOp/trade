# Trades, metrics, klines' taker buys, the premium index and the index price

Trade-level inputs (trade imbalance, trade VWAP) need the runner argument `--trade-ticks`, only with
`--execution quotes`, decided and passed like `--execution`; the pinned market day must hold trades for
every month of the trading window (`market_coverage`, `trades`). The source subscribes with
`subscribe_data(DataType("TradeTick", metadata={"instrument_id": str(instrument_id)}))` and reads the
tick as `data.data` in `on_data`. Trades are signal input only: they match no order and move no book.
A trade subscription the run does not serve (no flag, native `subscribe_trades`, paper trading) is
`TRADES_NOT_SERVED`; report the number of trades received in `replay_diagnostics`.

Open interest and long/short ratios need the runner argument `--metrics`, in either execution
environment, decided and passed like `--execution`; the pinned market day must hold them for every
month of the trading window it needs (`market_coverage`, `metrics`; research-start's readiness.md says which). The source subscribes with
`subscribe_data(DataType("Metrics", metadata={"instrument_id": str(instrument_id)}))` and reads
`data.data` in `on_data`: `sum_open_interest` (base asset) and the three ratios as `Decimal`, a ratio
the archive left empty as `None`, at the 4 decimals Binance's REST shows. Each row describes `ts_event`
and arrives at `ts_init`, 10 minutes later, on a whole minute; it is signal
input only. Rows can be missing, one or whole days (the replay's limitations count such days): compute a change from the rows'
`ts_event`, not from their count. Paper and Live read the same rows from REST, of at most 200 contracts. A source that follows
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
warm-up's klines define `on_historical_data(self, data)`: a list, right after `on_historical_bars`. Keep its rows
there, not through the source's own `on_data`: a replay fails on such a row.
Signal input only; Paper and Live serve the same rows. Reading them without the flag is
`KLINE_FLOW_NOT_SERVED`; a contract's period not imported to the end of a month it reads is
`KLINE_FLOW_MISSING`. A single kline may
come without them: its `on_bar` runs and no row follows, so match rows to bars by `ts_event` and decide what the
source does then; the result's limitations list them.

The premium index, the price Binance's funding rate is made of, needs the runner argument `--premium-index`, in either
execution environment, decided and passed like `--execution`. The source subscribes with
`subscribe_data(DataType("PremiumIndex", metadata={"instrument_id": str(instrument_id)}))` and reads `data.data` in
`on_data`: `close`, a `Decimal` of either sign, a share of the index price (0.0001 is 1 bp). It is the last value of
a 5-minute period: `ts_event` is that period's end, on the whole 5 minutes, and the row arrives 5 minutes later
(`ts_init`), after the bars closing then. Its price at the same moment is the one-minute LAST close whose
`bar.ts_event + 1_000_000 == data.data.ts_event`, not the latest bar's: five minutes of price moves are larger
than the premium.

- 0 is a value, a third to half of all closes on the hour: the index lay between the order book's prices to buy and to sell.
- A period may have no row (Binance took no sample, or Paper and Live could not read it in time; the replay's
  limitations count whole days): match rows by `ts_event`, not by their count.
- No warm-up: a source that averages 24 hours of it waits 24 hours in all three modes. Signal input only; Paper and
  Live serve the same rows.
- These closes give a funding rate closely: with A the interval's average, the n-th close weighted n (each alike in a
  1-hour interval), I the contract's `interestRate` in Binance's public `fapi/v1/premiumIndex`
  (0.0001 for most, 0 for BNBUSDT and many others), N the interval in hours and clamp to ±0.0005, before 2025-09-18
  `A + clamp(I * N / 8 - A)`, since then `(A + clamp(I - A)) / (8 / N)`, then the contract's cap and floor. N is 1, 4 or 8 and
  changes for a contract over time.

The index price, the spot price Binance weighs together from several exchanges, comes the same way: `--index-price`,
`DataType("IndexPrice", ...)`, `close` a price above 0, never 0 as the premium index often is. The basis is `last / index - 1`
with the LAST close of the same moment (above); a MARK price holds the funding rate, and replay and Paper do not
stamp it alike. It estimates a funding rate worse than the premium index does.

Reading one without its flag is `PREMIUM_INDEX_NOT_SERVED` or `INDEX_PRICE_NOT_SERVED`; a month of an active contract's
trading window not imported is `PREMIUM_INDEX_MISSING` or `INDEX_PRICE_MISSING`.
