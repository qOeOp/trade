# Native replay

Every native replay goes through the one replay entry (`replay.entry`, reached through the command
line: `replay explore`, `replay precheck`, `replay run`, `replay reproduce`): it exports the market
inputs, probes the CI-built image, writes the trial and its start receipt, then runs `python -m
engine.run`, the native auditor and the fingerprint in that image. Never start a replay or a probe
with `docker run` or `python -m engine.run` directly.

| Path | Role |
|---|---|
| `config.py` | The runtime contract, the fixed account, arguments, window parsing, the effective configuration, the runtime source identity, `--describe` and the runner's refusal codes |
| `load.py` | The hash-checked strategy source and its run identity, the exported market Catalogs, universe membership, the source's diagnostics, shared membership intersection, entry scopes and the lifecycle events rebuilt from the coverage receipt |
| `run.py` | The streamed `BacktestEngine` run, replay input construction and importable dynamic classes, lifecycle episodes, the capital observer, its expected MARK count and findings, and the execution binding check |
| `history.py` | The runner's warm-up at the trading start, one flow for replay, Paper and Live |
| `warmup.py` | The `WARMUP` declaration, the history ranges and adjacency it requires, and the bars a replay derives for it |
| `order_rules.py` | The order rules for replay, Paper and Live: a command that breaks one is not sent |
| `protection.py` | Stop-loss coverage, one judgment for the research audit, Paper and Live |
| `recovery.py` | The recovery check (`engine.run --recovery-check`): whether a source's Paper recovery reproduces its decisions |
| `tracks.py` | The kinds of signal data a replay streams, a row each ([Signal data](#signal-data)) |
| `strategy.py` | Shared native allocation, callback/cache/clock evidence boundaries, subscription declarations and the process-local failure/source registry |
| `fill.py` | What a minute offers a limit in Replay's bars execution, and the native fill model of Paper and quote execution |
| `native_csv.py` | The CSV parsing contract for native reports inside the image and on the host, an order's native state rebuilt from its events (`Replayed`), and the display line of their refusal reasons |
| `report.py` | Native reports, `order_events.jsonl.gz`, `fill_volumes.csv`, the `exposures.csv.gz` writer and `summary.json` with its statistics |
| `audit.py` | Independent audit of every run's native reports, submission timing, entry membership, stop protection and lifecycle terminations; its finding codes |
| `audit_prices.py` | The audit's price checks: commissions at the receipt rate, fills within their market, stops within the account, open positions' final equity |
| `compare.py` | The semantic fingerprint of one run's native reports (`python -m engine.compare`) |
| `compare_reports.py` | Engineering parity between two runs |
| `runtime/` | Image build inputs |

Paper trading (`paper.py`) is described in [paper/README.md](../paper/README.md#paper-trading), Live
execution (`live*.py`) in [live/README.md](../live/README.md#live-execution).

## Four inputs

The runner takes the strategy reference, the inputs, the window and the account, nothing else.

- **Strategy.** One complete source file, its entry class and SHA-256, and the execution binding
  every replay (exploration, precheck, sealed run, reproduction) passes the same way: the runtime
  identity and effective configuration the probe reported, refused as `EXECUTION_BINDING_MISMATCH`
  when they differ from what the runner resolves itself. The `replay-contract@v8` contract is in the [strategy-authoring
  reference](../.agents/skills/research-round/references/strategy-authoring.md). The file holds every
  rule and constant, sizing included; a variant is a new revision. There are no signal, exit,
  warmup or sizing options: a source declares the history it needs in `WARMUP` (below).
- **Inputs.** One market day ([`market`](../market/README.md))
  and the contracts: `--symbols SYMBOL ...` (Binance symbols such as `BTCUSDT`) or `--universe pool`
  (every contract the universe holds in some month of the trade window), and optionally the
  day's lifecycle bundle (`--lifecycle-bundle lifecycle-<day>`). The replay entry exports the
  day into one Catalog per contract and passes the runner `--market-root`, `--market-day`,
  `--universe` (the membership file it wrote) and the symbols; the runner checks each Catalog's
  `export.json` against the market day, the window and the one-minute timeframe. Every strategy instance
  receives its contract's membership as `universe_membership` ([UTC start, end) nanosecond
  intervals), as known at its clock (`engine.load.KnownMembership`): from the listing to the end of the current UTC month,
  and cut at the first PRE_CLOSE of its lifecycle episode only from that time on. A termination without a PRE_CLOSE cuts it at
  the termination itself; the audit then refuses an order or position still open there. The source manages exits, and the independent audit requires only-reduce orders
  outside those intervals and checks that old entry residuals have ended. A contract whose episode does not intersect the window gets no instance.
  In Paper and Live the months come from the host's `inputs/membership/<YYYY-MM>.json`, computed from Binance's public daily klines
  (`engine.membership`; docs/plans/paper-monthly-membership-20261111.zh.md), and a membership ends at the first read of Binance's contract list that
  shows the contract's delisting scheduled, until a read shows it withdrawn (`delisting_scheduled`): an entry outside it is not sent in
  Paper, ending `CANCELED`, and denied natively in Live (`entry_denied`, detail `entry_outside_membership`), and the run goes on.
- **Window.** `--start`, `--trade-start` and `--end` need an explicit `Z` or UTC offset (whole
  minutes, at most six fractional digits) and fall on the one-minute grid with
  `start <= trade-start < end`; the host timezone is never consulted, and the effective
  configuration holds them as `...Z` text.
- **Account.** Fixed in `config.py` (`ACCOUNT_CONTRACT`): one Nautilus margin account (100,000 USDT unless the
  runner argument `--starting-balance` gives another positive amount, which enters the account contract)
  shared by every instrument, the leverage `--leverage` (default 3, Binance's 1 to 125; the `bars` instruments carry
  margin rates 1, so an order and a position lock notional / leverage as on Binance; Paper and Live use the same
  leverage), one-minute bar execution (`execution_bar_minutes = 1`),
  the venue's maker and taker rates from the export receipts' assumed fees (maker 0.0002, taker 0.0005;
  a native `MakerTakerFeeModel`) and the stored funding. Fills
  use `engine.fill.MinuteFillModel`, the native default model with both probabilities 0, so it draws no random numbers,
  except in a minute that renews no level in the book, where rc7 would fill a limit from what an earlier minute left
  (#5317). One flat at the previous close offers a limit sent at its stamp its own close leg, once per side; one under
  four size steps of volume offers nothing. Any other limit there rests until the next bar that renews the level, or is
  cancelled if IOC or FOK. A market order sent at a flat minute's stamp takes what limits left of its close leg and the
  rest one tick worse, as the engine slips its own remainder, and is REJECTED if they left nothing, as in a minute
  with a range; in a thinner minute it still takes the old level. An order sent at a stamp before its own
  contract's bar of that minute (from another contract's bar or a timer at the stamp) still meets the previous
  minute's level: rc7 matches it at once, and a limit held back to that bar's legs rests as a maker and fills at its
  own price, further from the market. The audit refuses such a limit fill (`FILL_BEYOND_MARKET`, below). A limit
  sent before that stamp meets nothing until its contract's bar of the stamp begins (#5964): rc7 would match it again
  there on the rest of the last bar's last leg, and move the contract's last price to a maker's limit, so that its
  next bar got a leg it never traded. The stream puts a level, or one without a price, before every bar. Paper has
  rc7's own behaviour there, as its Sandbox takes built-in models only. A
  resting limit fills at its price only when a bar trades through it (a touch alone never fills),
  and the model adds no slippage (a market order still takes a quarter of the bar's volume at the
  close and the rest one tick worse). Each bar visits the extreme nearer its open first
  (`bar_adaptive_high_low_ordering`), which decides a stop and a target that fall in one bar;
  consumed liquidity is on (#5209: a level's size, once taken, returns only when the level's size changes, so a
  bar repeating a price with the same quarter fills less there, and market orders sent at one stamp share the
  close's quarter: one finding it all taken is REJECTED, which fails the run) and
  queue tracking stays off. The
  published `nautilus_trader==2.0.0rc7` owns data replay, orders, fills, funding settlement, risk,
  portfolio accounting and reports. No exchange trading credential is needed.

The export holds the stored one-minute LAST bars, one MARK price update per one-minute MARK bar,
funding updates, every complete daily LAST bar before `--end` and, with a lifecycle bundle, the window's
native `InstrumentStatus` (PRE_CLOSE, CLOSE) and `InstrumentClose` events; a contract whose stored trades stopped
and that no bundle lists gets one CLOSE status at its last traded minute's close (market `history.trade_halts`). The runner checks that
the engine consumed exactly the exported counts. There is no second matching or account engine.

A source declares `WARMUP = {period: bars}` (`warmup.py`), keyed by Binance kline period (1, 3, 5, 15, 30
minutes; 1, 2, 4, 6, 8, 12 hours; 1 day). The keys are also the periods whose Binance klines it may subscribe to
(`{id}-{P}-LAST-EXTERNAL`); a period it only subscribes to has 0 bars. An instance's start T is the later of `--trade-start` and its contract's listing or,
while a declared history does not hold yet, the first whole minute at which it does. At T the runner requests,
for each period P with n > 0 bars, `{id}-{P}-LAST-EXTERNAL` over [floor(T, P) - n P, floor(T, P) - 1 ms]. The
source's `on_historical_bars` receives the n adjacent bars once per period, each stamped 1 ms before its bucket
ends, and then its `on_start` runs, after the data that arrives at T itself (`ts_init` T), whether T is the window's
start or later. It sees no data stamped before T nor any arriving at T, and until `on_start` its orders are
`ORDER_RULE`. It cannot request data itself: a `request_*` call is `SUBSCRIPTION_OUTSIDE_CONTRACT`.

`WARMUP` may also hold `"FUNDING": n`. Before `on_start`, the source's `on_historical_funding_rates` then receives
the last n funding settlements at or before T, each the native update a replay streams for it: the rate, with
`ts_event`, `ts_init` and `next_funding_ns` at the settlement time. A settlement stamped T itself is in the history,
since no live update of it reaches a source that starts at T. A replay reads them from the export's settlements of
the window, so T waits until the window holds n of them. Paper and Live read them from Binance's public
funding-rate history (`fapi/v1/fundingRate`, no credential), which answers the monthly archives' settlement times,
millisecond jitter included, and rates; fewer than n is `WARMUP_INSUFFICIENT`.

- One-minute bars come from the window's export. Every longer period's history is Binance's own klines of that
  period (`{id}-{P}-LAST-EXTERNAL`), which the export holds from the contract's start (market import-klines); a
  declared period with no kline in the export is `KLINE_INTERVAL_NOT_HELD`, naming the import to run.
- A declared period's live bars are the same klines: the replay streams the export's, stamped 1 ms before the
  bucket's close, and Paper and Live subscribe to Binance's (docs/plans/venue-klines-20261208.zh.md). The first one
  a source sees after T is the bucket holding T, whole, with no warm-up of minutes. At one `ts_init` a replay hands a
  contract's one-minute bar first, then its klines closing with it, the shorter period first, then the funding,
  metrics and timers due at that close (`engine.run.market_events`); the runner checks that the engine consumed the
  export's counted events and the declared periods' klines. Binance sends the minute and each kline as separate
  messages in no fixed order, so Paper and Live hold a kline until its contract's minute closing with it has come, and
  an event due at a close until each subscribed kline closing there has come (`engine.boundary`); neither waits past
  the contract's next minute.

A declared kline the export lacks though it holds all its minutes (no source had it, or its import was refused or never
reached it) refuses nothing while another contract holds the period: the summary's limitations name each such contract,
period and span (`klines_absent`). Of klines from before `--start` the export holds no minutes, so one missing from a
history shows only as a later start or none.

A contract whose history never holds in the window gets no instance. A deferred start and a missing instance
are summary limitations, and a run in which no contract can start is `WARMUP_INSUFFICIENT`.

Paper and Live warm a source the same way at their own T, the first whole minute at least 30 s after their
pre-read (`warmup_read.preread`). The pre-read reads every contract's klines that had closed 15 s before it began, and the
declared funding history of all contracts at once (`fapi/v1/fundingRate` without a symbol), on a few threads at half
of Binance's per-IP limits (`rest_pace.py`), so hundreds of contracts spread their reads over minutes
(`docs/plans/paced-two-phase-warmup-20261203.zh.md`). From T + 15 s (a just-closed Binance kline was final by then in every probe) they fetch
the declared history from Binance's public klines (`klines.py`, no credential) into a
temporary Catalog, the pre-read's rows and those that closed since made bars together, and request them natively
as a replay does, and read the declared funding settlements. The first live minute must close at T + 1 min.
Nautilus subscribes a Binance connection's streams 300 ms apart, up to 200 a connection, so a pool's minute
subscriptions take up to a minute. From T − 45 s each contract's one-minute history up to T − 1 min is
written and requested first, in the same order, so the native cache holds the same minutes as a replay's (rc7 skips
a cached bar older than the newest), and only then is the minute stream subscribed (`warmup_venue.WarmupActor.prime`).
The mark prices and the declared longer klines are subscribed at T − 45 s as well and for the run, the klines handed to
the source when it starts; one that closes at T is subscribed from T + 3 s (`warmup_venue.WarmupActor.hold`, `hold_closed`).
The longer histories whose klines had all closed by the pre-read are written and requested then too; their answers are
held, and the source gets every history after T in the order declared. rc7 lists the whole Catalog for every request, so
the Catalog holds the files of two contracts at a time, each while its requests are answered; one unanswered for 5 s no
longer keeps the others waiting (`warmup_venue.Turns`).
Binance stamps a settlement at its hour or some milliseconds after it. At a T on a settlement hour, a replay streams
a settlement stamped after T to a source subscribed in `on_start`, and never one stamped T itself (a declared funding
history holds it); the live stream passes it before a Paper or Live source subscribes. For a source that defines
`on_funding_rate` and starts on a whole hour, the warm-up therefore reads the funding-rate history too (declared or
not, with the same wait and deadline). When the source subscribed to its contract's funding by the end of `on_start`,
a settlement stamped after T then goes to `on_funding_rate`, the replay's update at the replay's stamps and rate.
Later settlements come from the stream (`engine.cadence`): the settled rate, stamped at the settlement's hour where a
replay stamps Binance's settlement time (0 to 7 ms later in the settlements of 2026-11 sampled, 13 ms in one of
2025-10).
Binance changes a contract's funding interval between 1, 4 and 8 hours after a settlement and settles at its
multiples. The warm-up waits for the settlement that the interval now (`fapi/v1/fundingInfo`) makes due at or before
T, not the one the latest settlements' spacing predicts; in the stream, an estimate that names a later time before
the named one has come is no settlement.
Klines that miss or are not adjacent are `WARMUP_INSUFFICIENT` or `WARMUP_NOT_ADJACENT`, and a fetch or delivery not
done by T + 55 s, or when the first live bar comes, is `WARMUP_TIMEOUT`. The limit is T + 45 s when the first live
minute ends an hour (a funding settlement), when a declared longer kline is left to the source (one that closes at T),
whose subscription holds up its connection's minutes, or when the node started too late to subscribe before T
(`warmup_venue.Warming._warming_limit`). No order can go out before the warm-up ends. Paper refuses the run and Live
stops it.

Paper and Live also check the contract's terms against the market's (`engine.contract_terms.TERMS_COMPARED`: tick size,
step size, minimum notional): Paper against the terms `paper start` wrote from the run's market day, at start (the
loaded instrument) and for each entry; Live at its first start against the terms `prepare` read from the
market's latest day, and at each entry's admission against those Nautilus loaded at this start. For an entry both read Binance's `fapi/v1/exchangeInfo` then (`engine.contract_terms.venue_terms`), off the node's thread. rc7's own hourly reload of the loaded
instruments is off in both (`engine.realtime`), as they compare with what they loaded. Paper hands the Sandbox a contract on its finer tick when its 30-second contract read shows one (`engine.paper_terms.finer`), as the Sandbox fills no order at a price off its tick. The entry waits unsent while bars, timers and
reduce-only orders go on (`engine.paper_terms`), and a Paper checkpoint is not cut while one waits. An entry
its source cancels while it waits (a market exit cancels it too) is never sent and ends `CANCELED` natively
(`engine.unsent`): in Paper once its read is done, in Live on the Observer's next tick. One a source submits
during its market exit does not wait: it is denied at once, as in a replay, in Paper by Nautilus and in Live by the
entry gate (`entry_denied`, detail `entry_during_market_exit`), and Live's run goes on. A difference is
`TERMS_CHANGED`, with both values: the entry is not sent and the run stops; reduce-only orders are not checked. Both go on
after a finer tick or a smaller minimum notional (`engine.contract_terms.still_sendable`): only that contract's entries are refused, until the next start (`engine.live_terms`), or in Paper (`entry_not_sent`, `TERMS_CHANGED`) the run's resume, loads the new terms,
on which it trades again. A Paper resume may hold positions and orders of the contract; a smaller minimum notional, or an order whose price is off the loaded tick, ends the run there. Paper refuses an entry whose terms Binance's answer lacks the
same way. When Paper's read fails (a Binance ban, a lost connection) it says nothing of the terms: that entry alone is not
sent, is journalled as `entry_not_sent` (`PAPER_TERMS_UNREAD`), and the run goes on. Every entry Paper gives up while the run
goes on ends `CANCELED` natively, whatever withheld it, so that a source which waits for its order's end enters again; one still
waiting as the run pauses does too, before the source's state is saved for the resume. Three
are only journalled: one a source submits in answer to that end at a pause, which could go on without end; one past its contract's delisting time, where the audit takes no order event, and one whose order the
source had submitted before. Both admit an entry only on an active USDT-margined perpetual (`engine.contract_terms.venue_inactive`: status
`TRADING`, contract type `PERPETUAL`, margin asset `USDT`): Binance keeps sending bars of a `SETTLING` contract.
Paper then does not send the entry, journals `entry_not_sent` (`PAPER_INSTRUMENT`) and goes on, as Live denies an
entry on a contract that is not `TRADING` and goes on (a Live contract whose type or margin asset changed is
`LIVE_INSTRUMENT` and ends the run; Binance does not change those under a symbol without its status). An entry whose own
read shows the contract's delisting scheduled is not sent either (`PAPER_NOT_A_MEMBER`; Live denies it natively as one outside its membership).
rc7's loader gives no instrument for a contract whose status on Binance is not `TRADING`: `paper start` leaves one out of
a pool's or last replay's, as a replay gives none to a contract that terminated before its window, and the run journals
it (`instrument_status`); it refuses a named one (`PAPER_INSTRUMENT`), as Live does. A resumed run keeps every contract
it started with, its instrument, position and orders being in its checkpoint, but rc7 then drops the klines, marks and
funding estimates of one that stopped trading: the runner waits for none and sends no order of it
(`engine.paper_session.Session.ended`). A position of one Binance only paused (`Session.paused`) is still checked for
its stops. One without an instrument for any other reason is `TERMS_CHANGED`. A replay never meets a change: it trades
the whole window on one terms snapshot per contract
(`market.instrument`). Paper's Sandbox cannot take the replay's margin rates (rc7's Python cache cannot
replace an instrument), so it keeps the loader's 0.1 and sets its leverage to `--leverage` x 0.1, which locks the
same margin; a loaded contract with other rates is `TERMS_CHANGED` too. Live never sets leverage: the venue's
symbol leverage must equal the run's (`LIVE_MARGIN_MODE`).

The runner argument `--execution` chooses the execution environment, and the choice is part of the
account contract in the effective configuration (so of every run's identity and of the comparability of
runs); a source never chooses it (`ENVIRONMENT_DECLARED` if it declares `QUOTE_EXECUTION` or a margin
rate). `bars` (the default) is the bar environment above. `quotes` needs `--initial-margin` and
`--maintenance-margin` (decimal strings, 0 < maintenance <= initial < 1: the Binance bracket of the
strategy's largest position; `MARGIN_RATES_INVALID` otherwise, also when bars is given a rate): the
export's best bid/ask quotes (inferred at export from the stored Binance aggTrades under a declared
rule, both sizes the instrument's max quantity) are streamed to the venue and drive matching on an L1
book, bar execution is off (bars only feed signals; the source cannot subscribe to the quotes), the venue's native liquidation is on
(`liquidation_enabled`, trigger ratio 1.0, open orders cancelled first) with the standard margin model
(initial and maintenance margin are each notional x the rate, neither divided by leverage), and the instruments carry the
two rates. So in `quotes` `--leverage` takes no part in margin: it is still validated and recorded as the account's
`default_leverage`, in the effective configuration and so in the run's identity, and the venue is given it, but the
standard margin model ignores it.
An active contract whose export holds no quote in some UTC month of its trading window (from its trade start to the
window end or its termination) is `QUOTES_MISSING`, naming each such month: there bar execution is off, so a month
without quotes would replay without matching. The quotes count in the consumed
events. The summary names the environment (`execution`) and its limitations state the model, which is
declared, not the exchange's: the liquidation values positions at the cached best bid/ask, not the mark price
(the reported equity and exposures use the mark, as in bars); the maintenance margin is fixed at the position's average
entry price; fills take the best price with no depth; the quotes themselves are an inference from trades (see
`market/README.md`).

The effective configuration (`--describe`) holds `runtime_contract`, `execution_bar_minutes`,
`market_root`, `market_day`, `universe_path`, `universe_sha256` (the membership file's bytes),
`symbols`, `start`, `trade_start`, `end` and `account`; its digest leaves out the two host paths, so
the registration's probe and the replay compare the same digest. A runner refusal starts with a
code of `config.REFUSALS`.

## Signal data

What a replay streams besides bars, MARK, funding and lifecycle events is a row of `engine.tracks.TRACKS`, and only what the
run asked for. Each kind reaches a source as `CustomData` through `subscribe_data` and `on_data`, never the venue, so it
fills no order and moves no book; the quotes of the quote environment go to the venue alone. How a source reads each is in
the research-round skill's [trades and metrics](../.agents/skills/research-round/references/trades-metrics.md).

| Kind (count in the receipt) | Asked by | `DataType`, payload | `ts_event`; `ts_init` | Paper and Live |
|---|---|---|---|---|
| `quote` | `--execution quotes` | none: the venue's alone, and `subscribe_quotes` and `subscribe_data` of a `QuoteTick` are refused | the trade it is inferred from; the same | none |
| `trade` | `--trade-ticks`, an option of the entry that the runner never gets; needs `--execution quotes` (`TRADE_TICKS_NEED_QUOTES`) | `TradeTick`: native `TradeTick`, one per aggregate trade | the trade; the same | not served |
| `metrics` | `--metrics` | `Metrics`: `engine.strategy.Metrics`, open interest and three ratios at the values REST shows (`metrics_rule` in the receipt) | the archive's `create_time`; 10 min later, or with `METRICS = "1-HOUR"` only minute 35's, 20 min later | `engine.metrics`, for at most 200 contracts, or 700 hourly (`METRICS_OVER_LIMIT`; a replay says so in its limitations) |
| `kline_flow` | `--kline-flow` | `BinanceBar` of a declared kline longer than a minute, by its `bar_type`: trade count, quote volume, taker buys | the kline's, right after its bar; `on_historical_data` gets the warm-up's | rc7's client, after every kline (`engine.flow`, `engine.boundary`) |
| `premium_index`, `index_price` | `--premium-index`, `--index-price` | `PremiumIndex`, `IndexPrice`: `engine.index_klines.IndexClose`, the close of a 5-minute kline | the close, on the whole 5 minutes; 5 min later | `engine.index_read` |

- **Refusals.** A UTC month of a planned contract's trading window without a quote or trade is `QUOTES_MISSING` or
  `TRADES_MISSING`; one the market has not imported, `METRICS_MISSING`, `PREMIUM_INDEX_MISSING` or `INDEX_PRICE_MISSING`,
  while days without a row in an imported one are a limitation. A month in which the stored minutes show that a contract, no
  member, did not trade needs no metrics (`engine.warmup.metrics_due`). Nor does one before its first stored minute, unless it is a
  member there; the result lists those months, since earlier bars that were never imported look the same. `KLINE_FLOW_MISSING` goes by the klines read, the warm-up's included; up to
  200 single klines without a row are listed as a limitation. Subscribing to any other kind the run does not stream, or for a
  contract outside it, is the kind's `_NOT_SERVED`: a replay is refused after the chunk, Paper at the tick, Live at once. So is native
  `subscribe_trades`, in every mode.
- **Identity.** The flags in `engine.tracks.FLAGS` stay out of the effective configuration (`--execution quotes` is its `account`): the exported files carry them into the input
  identity. The receipt counts a kind only when it was asked for (quotes always, else 0).
- **Paper and Live** serve every kind but trades and quotes, of every contract of the run, without a credential.
  `engine.feed` reads the metrics and the index closes from REST and hands each over at the replay's stamps and values on
  its first one-second tick at or after `ts_init`; a row REST lacks by then is skipped, a missing ratio is `None`. The
  request limits are one process's: two runs on one IP can exceed Binance's. After an unsubscribe no row reaches
  `on_data`.
- **Records.** Each run records the metrics and index closes its source was handed, and each unsubscribe
  (`<kind>_unsubscribed`): Live in its [evidence pack](../live/README.md#evidence-pack), Paper in `events.jsonl`;
  `paper compare` and `live compare` check them against the archive's. Nothing records `kline_flow`: they replay a source
  that reads it with the flag. Paper's `on_data` for a row runs with the held callbacks at the next data dispatch, Live's
  at once.

## Native strategy allocation

The runner allocates every source: replay, Paper and Live call `Strategy.__new__` with
`engine.strategy.source_config`, which holds the run's strategy ID, HEDGING (a position per entry order), UUID order
IDs (the order factory's sort in the order the orders were made, `engine.order_rules.OrderFactory`: the native cache lists
and cancels orders by ID; only a native `market_exit`'s closes keep random ones), no native stop, GTD or
contingent-order management (the venue expires GTD orders, the runner ends the run, and the order rules below refuse
contingent orders) and a market exit that only reduces. The source's `__init__(self, instrument_id, bar_type, **kwargs)` calls `super().__init__()`. A source that
defines `__new__` or names `StrategyConfig` is `SOURCE_REACH`; one whose configuration differs after construction is
`SOURCE_CONFIG`; one whose classes define `on_stop` is `ON_STOP_DEFINED`.
A name nothing would answer to is refused at load, unless the source reads it itself: an `on_...` method native `Strategy` does not
have (`CALLBACK_UNKNOWN`), and a near miss of `WARMUP` or `METRICS`, or either of them at module level or set on `self`
(`DECLARATION_UNKNOWN`).

## Subscriptions, orders and stop coverage

Replay, Paper and Live wrap the source in the same three rules (`docs/plans/r1-runtime-contract-20261110.zh.md`).
A breach is not carried out: a replay refuses once the current chunk ends and Paper stops at its next tick, both with
the breach's code; Live refuses at once and takes the STOP path.

- Subscriptions (`engine.strategy.Subscriptions`): Binance's `LAST-EXTERNAL` klines, one-minute and of a period the
  source's `WARMUP` declares (a native `INTERNAL` aggregation is refused), MARK, funding, instrument status and close, and the custom data a replay streams, and a
  declared kline's `BinanceBar`.
  Every other bar type and every other native `subscribe_*` or `request_*` of the installed `Strategy` (quotes, books,
  index prices, option data, instruments, signals, topics, socket states; history comes only from `WARMUP`), and the
  Binance client's other custom data (the types of `nautilus_trader.adapters.binance`), is
  `SUBSCRIPTION_OUTSIDE_CONTRACT`. So is anything of a contract the run does not hold, more than the metadata
  `instrument_id` on custom data a run streams, and a custom type no run streams in a source that publishes none; native trades
  and unstreamed custom data keep `TRADES_NOT_SERVED`, `METRICS_NOT_SERVED` and `KLINE_FLOW_NOT_SERVED`. Paper and Live stream no trades and
  read metrics, the premium index and the index price from REST. Paper and Live give the source one MARK a minute and one funding update per settlement
  (`engine.cadence`), as many as a replay gives, but not the same MARK: a replay's is the minute's closing MARK,
  stamped 1 ms before the minute ends (`market.writers.write_marks`); Paper's and Live's is the first live update
  of the new minute. A source following a contract's status gets PRE_CLOSE in Paper and Live once Binance has scheduled
  the contract's delisting, which rc7's adapter never sends (`engine.delisting`, read every 30 s): at the first exchangeInfo read that
  shows it, not at the notice's publication a replay stamps it with. Both journal that instant, and the replay `paper compare`
  and `live compare` run gives the source its PRE_CLOSE then. In Paper it then gets CLOSE the same way, at the read
  that shows the contract delisted; the adapter's own status poll is off there, as its CLOSE would shut the Sandbox before
  the settlement below, so no other status (a halt) reaches a Paper source.
- A contract Binance delists while a Paper run trades it is settled by the run (`engine.settlement`, #6390), whether the run
  was up or is resumed later: its orders are canceled, its sources send no more on it, and each position is closed by a
  reduce-only limit order (IOC, ID `EXPIRATION-PAPER-<position>`) that Nautilus fills, with fee and PnL, at the price
  Binance's own settlement trades end at. That price is inferred: Binance publishes none, so it is used only when the price
  index of the 30 minutes before agrees. It reaches the Sandbox over Nautilus's external message bus, a stream of the run's
  own Redis: the contract with that price's decimals as its tick, then one of those trades. The journal says `delisted`, then `settlement`: the
  price and its evidence, `filled_at` when the fill is at another price, or the reason none was made (no price, one the index
  disagrees with, no answer for an hour, none of those trades as large as the position); the position then stays open at its last mark and the run goes on. The sealed run repeats it under
  `limitations`. `paper compare` gives its replay the same time and price (`run_settlements` in the input identity), at which
  the engine settles; the two orders pair, and their difference in type and time has the cause `settlement`. No research
  replay takes an inferred price.
- Orders (`engine.order_rules`, code `ORDER_RULE`): positions are HEDGING, so each entry order opens its own position
  and a strategy may hold long and short positions and entries on one contract together (user, 2026-11-11; the
  simulated venue is HEDGING too, since on a NETTING venue a reduce-only exit of a virtual short is canceled while the
  net is long). An entry is a base-quantity LIMIT or STOP_MARKET order (a market entry is a marketable limit); the
  strategy's open positions on the contract at their average open price and its open entries at their limit or
  trigger price, both sides added, with the new entry stay within 3 times the native portfolio's USDT equity;
  an exit is reduce-only, names its strategy's open position and fits it, and one position's working stops hold at
  most its quantity; no modifications, order lists, emulation,
  execution algorithms, contingent or linked orders, quote quantities or order parameters; every order is one
  Nautilus's Binance client sends (no TRAILING_STOP_LIMIT or MARKET_TO_LIMIT; time in force GTC, IOC, FOK or GTD;
  trailing offsets of 10 to 1000 basis points) and triggers on the default price (replay and Paper match any other trigger
  on the bar's price, Binance on its own); a GTD order is a LIMIT, STOP_LIMIT or LIMIT_IF_TOUCHED order (the types
  the client sends GTD), not post-only, expires on a whole second (the client denies a fraction of one) and at
  least 605 seconds after the strategy submits it, by the strategy's clock (Binance's 600 seconds plus the margin
  Live leaves for an entry's account check, see [Live execution](../live/README.md#live-execution)); a strategy cancels and closes only its own orders and
  positions; every order is on the strategy instance's own contract. A source naming `submit_order_list`,
  `bracket`, `add_exec_algorithm` or `close_all_positions` is refused at load. The rules, Paper and Live sit before
  the source, so an order command (`submit_order`, `modify_order(s)`, `cancel_order(s)`, `cancel_all_orders`,
  `close_position`, `market_exit`) reached through `super()` or a strategy class would reach the venue past them.
  The same holds for a data command (`subscribe_*`, `unsubscribe_*`, `request_*`), which `Subscriptions`, the
  warm-up and Paper refuse or record before the source, and for the runner's own `cache`, `clock`, `order_factory` and
  `shutdown_system`, whose names are therefore not free for a source's class attributes. So a source is refused at load (`ORDER_RULE` for an order
  command, `SUBSCRIPTION_OUTSIDE_CONTRACT` for a data command, `SOURCE_REACH` for the last four; `engine.source_check.bypass_findings`) when it uses a strategy class
  (native `Strategy`, a source class extending it, an alias of one, a classmethod's `cls`) other than as a base,
  class check, `super()` argument, class pattern, `is` operand, annotation, text or reader of another attribute;
  uses `super()` in a strategy class or a class it extends other than to read another attribute at once; defines
  a hook that receives a class (`__init_subclass__`, `__set_name__`, descriptors, instance and subclass checks)
  or a metaclass; decorates a strategy class or gives it a base other than a name; rebinds a builtin the check
  trusts (`isinstance`, `super`, `classmethod`, ...); or uses `classmethod` other than as a decorator.
- Stop coverage (`engine.protection`): a position is covered when its own reduce-only stops (submitted with its
  position ID) on the closing side that are ACCEPTED (neither triggered nor filled) hold its quantity in unfilled
  quantity. The replay's and Paper's venue resizes a working reduce-only order to its position after each fill;
  Binance resizes nothing, so a source that never replaces a stop after its position grew passes here and is
  stopped in Live (research-round's authoring rules judge a stop by its submitted quantity less its fills). Native
  order events do not name a resting stop's position, so the replay audit sums positions and stops
  per strategy, contract and side; with one position's stops held within its quantity, that is the same judgment. While a triggered stop
  closes the position (with the other stops its unfilled quantity still holds all of it), each stop fill starts the
  gap again: closing over several thin minutes is no gap, a minute without a fill is. The audit applies this only to
  a side with one open position, because it cannot tell whose a resting stop is. A gap longer than one
  minute of event time fails a replay's audit, is journalled once as Paper's `protection_gap` (there and in the
  audit of its seal 30 seconds later while a stop closes it, for the next bar to arrive), and stops Live after
  30 more seconds for its open-order check.

## Streaming and memory

`BacktestNode` with one data configuration per contract and type keeps memory that grows with the window: without
a chunk size rc7 loads every configuration whole and sorts them, and with one (its streaming path) it reads each
configuration in pages and merges the pages, which still grows with the window (on one-minute bars, 40 contracts
took 2.8 GiB for three months and 5.3 GiB for six, about 0.26 GiB per million events). The runner therefore drives the pinned
`BacktestEngine` itself. Bars and MARK updates (and quotes and trades) come from the exported Catalogs through
`ParquetDataCatalog.query`, one query per data type and UTC day, merged by `ts_init`. The runner passes the files
that hold rows of that day (found from each file's row group statistics), but rc7's default
`optimize_file_loading=True` turns the listed files into their parent directories, so the day's `start` and `end` limit
the rows, not the file list; funding and lifecycle events are read whole. Events of one
`ts_init` keep the node's order (contract by contract: MARK, quotes, trades, metrics, premium index, index price, funding, bars, status,
close; one millisecond's trades in aggregate trade ID order, after its quotes, so a market order a trade
prompts fills at the quote that millisecond ends with) and the engine gets the node's chunks (50,000
events, extended to the last event's `ts_init`). On the same inputs this gives the node's reports,
event history, exposures and fingerprint; the runner adds each instrument once where the node added
it once per configuration, which renumbers the venue order and trade IDs only. Six months of 23
contracts on one-minute bars peak at 0.7 GiB (0.9 GiB with the earlier seven-day reader). The
capital observer writes exposure rows as it values them and prints one JSON progress line to
standard error every minute of wall time (simulation time, MARK updates, valued timestamps, RSS).

## Explore a source

```bash
uv sync --frozen
STRATEGY_WORKDIR=$(mktemp -d /tmp/trade-draft.XXXXXX)
uv run --frozen python -m cli.main candidate export --candidate STRATEGY-ID@N \
  --output "$STRATEGY_WORKDIR/strategy.py"
uv run --frozen python -m cli.main replay explore --line LINE \
  --strategy-file "$STRATEGY_WORKDIR/strategy.py" --strategy-class ENTRY-CLASS \
  --output "$STRATEGY_WORKDIR/pool" -- \
  --universe pool \
  --start 2021-03-01T00:00:00Z --trade-start 2021-10-01T00:00:00Z \
  --end 2024-10-01T00:00:00Z
```

A draft file needs no export. The trading window (`--trade-start` to `--end`) lies inside the open line's
development period, here 2021-10-01 to 2024-10-01; the warm-up before it may start earlier. Exploration
hashes the file it runs; a sealed run binds the source
to the ledger's revision, its commit and exact source hash. `replay_diagnostics`
supplies source counters and `replay_integrity_findings` source failure findings; any finding or
denied/rejected order fails the run.

## Runtime image

The [`runtime-image`](../.github/workflows/runtime-image.yml) workflow builds two images on separate native arm64
and amd64 runners for `linux/arm64` and `linux/amd64`, and pushes both to `ghcr.io/qoeop/trade-runtime`, labelled with
the commit each was built from (`org.opencontainers.image.revision`). Neither holds strategy bodies, Dolt
configuration or research records, and neither is built on a workstation; there is no local registry or hand-written
runtime identity. Both pin `PYTHONHASHSEED=0`, so string hashing, and with it the iteration order of a set of
strings, is the same in every process that runs a replay.

- **Replay image** ([`runtime/replay.Dockerfile`](runtime/replay.Dockerfile)): Python, Nautilus, the locked
  dependencies and only the replay closure, the import closure of `engine.run`, `engine.audit` and `engine.compare`
  (`RUNTIME_SOURCE_PATHS` and `AUDIT_PATH` in `config.py`). Research identifies a run by this image's digest, so a
  main build runs only when a replay input (a closure file, `pyproject.toml`, `uv.lock`, the Dockerfile or the
  workflow) differs from the commit the last main build (`main-built`) was built from, and `main` moves only to a
  later build of a different image. A Paper, Live or tooling change, or a build that produced the same image, leaves
  `main` on its digest, and earlier runs stay comparable. CI scripts and tool configuration are not replay inputs:
  ruff and mypy read `ruff.toml` and `mypy.ini`, and `pyproject.toml` holds only the project and its dependencies.
  `dependency_lock_sha256` (`config.py` `runtime_lock`) hashes only what `uv sync --no-dev` installs from `uv.lock`:
  the packages the project's runtime dependencies reach, without the project's own version. A ruff, mypy or type-stub
  pin, or a release (which bumps only the project's own version, in `pyproject.toml` and in `uv.lock`'s editable
  package), therefore rebuilds nothing and keeps every replay identity. Tags: `main`, `main-built`,
  `pr-N`, `sha-COMMIT`.
  `tests/runtime/test_replay_closure.py` keeps the closure, both source lists, the Dockerfile's copies and the
  workflow's replay paths equal.
- **Execution image** ([`runtime/Dockerfile`](runtime/Dockerfile)) for Paper and Live: the replay image's steps
  unchanged, then the pinned Redis and the rest of `engine/`. It is built whenever an `engine/` file or another image
  input changes, or the tests its check runs (`tests/engine/`, `tests/live_loopback/`). Tags: `exec-main`,
  `exec-pr-N`, `exec-sha-COMMIT`. Its tested digest is the release's runtime
  (`TRADE_RUNTIME_IMAGE`, deploy/README.md), and `paper start` and `paper serve` default to `exec-main`;
  Live runs the release's digest, which each run freezes when it is prepared.

Each image's shared tags are published after both native checks pass and the reports of their protected-entry replay
(`tests.engine.test_fill_model.audited_replay`: a market entry with its reduce-only stop, written and audited by the
product) compare across the two CPUs. Per-platform tags append `-arm64` or `-amd64`. The replay image's check proves
it holds only its closure and that replay passes its audit; the execution image's also exercises the pinned Redis
snapshot/reload, the engine tests and the Live loopback tests that start a run again on its Redis
(`tests.live_loopback.harness.needs_redis`).
They do not replace the paired CLI acceptance below, including nonzero funding and the intended strategy and market
inputs.

A replay command without `--runtime` pulls `main` and records the manifest digest it resolved;
`--runtime` takes another CI tag or digest reference. The identity (`image_ref` with its
`@sha256:` digest, `image_digest`, `platform`, `runtime_contract`, `build_revision`) is read from the
image (`runtime.image.resolve`), and
`python -m engine.run --describe` inside it reports its code hashes and the resolved
configuration. Replay and audit run with no network, a read-only root, read-only source and input
mounts and one writable report mount. A freeze or confirmation accepts only a run on an image
whose revision is on origin/main and whose observed code equals that commit's bytes.

The v8 source proof covers every file of the replay closure. The probe reports one hash per path
(`source_files_sha256`). For main-build validation, the required paths come from the unique literal
`RUNTIME_SOURCE_PATHS` tuple in the trusted Git revision, read without executing it, and must equal the
contract's layout.

The project is an installable package: `uv run --frozen --project REPO python SCRIPT` imports
the product packages (`engine`, `market`, `ledger`, `report` and the rest) from a script anywhere, and the image imports `engine` from any
directory. A Nautilus probe is such a host script; it needs no `PYTHONPATH` and no `docker run`.

## Reports

Besides the native orders, fills, positions, account and returns reports, the runner writes
`order_events.jsonl.gz`, `exposures.csv.gz` and `fill_volumes.csv`.

`fill_volumes.csv` gives every native fill (by event ID) the open and LAST volume of the one-minute execution bar it
met: in bars execution the last bar stamped (at its close) at or before the fill, in quotes execution the bar of the
fill's minute. Without one both are empty. The ledger seals the fills' share of that volume from it
(`capital.participation@1`); a run without the file is not sealed.

`order_events.jsonl.gz` holds the unchanged `to_dict()` of every native event of every cached order,
read after the replay: initialization, submission, acceptance, updates, fills, cancellation and
expiry, which the terminal order rows lack. Orders are grouped by client order ID and keep their own
event order; line order across orders is not the engine's processing order. The gzip header time
is zero, so equal histories give equal bytes; event IDs are fresh UUIDs in every run.

In `exposures.csv.gz`, a row labelled with one-minute bar timestamp T holds a position as it stood at T, after
its fills and funding stamped at or before T and none later, valued with the native
`Position.notional_value` and `Position.unrealized_pnl` at T's MARK. An observer values the
positions once the first MARK of the next timestamp shows T's events complete, taking a position changed or
closed since T as rebuilt natively from its own events up to T, and the runner values
the last timestamp after every component stopped. It adds no timer: in probes a five-minute timer
made a run with many resting orders more than ten times slower. Balances and margins are not
repeated: use the latest account state at or before T. A held contract without a
MARK at a bar (a hole in its one-minute data) is valued at its latest MARK while that is at most 60
minutes old (`engine.config.MARK_CARRY_MAX_MINUTES`, an uncalibrated example value); each such hole is one
interval in the summary's `mark_carry` and a limitation. A run fails integrity if a timestamp or an
open position goes unvalued: one `CAPITAL_VALUATION_GAP` finding per unvalued interval.

During its warm-up a source receives its history and sends no order (`ORDER_RULE`). The
independent auditor checks native `OrderSubmitted` and `OrderEmulated.ts_event` against
`summary.trade_start_by_strategy`, captured from the runner's plan before source construction. Each
submitting strategy instance uses the later of the global trading start and its own input readiness
(listing and declared history included), even when its order targets another contract. A submission
before that instant is `ORDER_BEFORE_TRADE_START` and makes the entire run invalid, including an
unfilled order; exactly at it is allowed by this check. Missing or invalid starts or unplanned
submitters are `TRADE_START_INVALID`; with the input coverage receipt the auditor also checks the
window, exported instance identities and listing floors. It never uses source diagnostics or a
mutable strategy attribute as the start. There is no runner-side order interception or timestamp
repair. Causal input clocks remain a separate source-review obligation. Old summaries lacking this
metadata cannot pass the new audit; old pinned images and sealed verdicts are unchanged. New code
requires a CI-built image digest before research replays can use this boundary.

Outside an instrument's entry membership (including PRE_CLOSE and monthly universe gaps), every
exit and protective order must carry native `reduce_only=True`; an unmarked intended exit also fails.
`load.entry_windows` rebuilds intervals from the trusted coverage receipt with the same
`episode_membership` intersection used by the runner. `audit.entry_findings` checks the actual target
instrument, native submissions/emulation/releases/updates/fills and each old entry's remaining quantity.
A resting entry or partially filled entry must have its remainder ended by native cancellation/expiry
at the cutoff, even if it never fills. Cancellation/expiry at the cutoff is allowed; an entry fill
there still fails. There is no one-bar tolerance, forced exit at pool removal or automatic cancellation;
rejoining the pool restores entry permission. The pinned PRE_CLOSE does not itself reject entry
orders; CLOSE rejects even exits. A GTD requested expiry between matching events can produce its
native OrderExpired only at the next matching event: ensure the native cancellation/expiry is complete
by the cutoff, do not substitute the requested deadline. Violations are
`ENTRY_ORDER_OUTSIDE_MEMBERSHIP`; absent/invalid receipts, scope or native flags are
`ENTRY_SCOPE_INVALID`. No new ledger field or net-position execution model is added. Native settlement
orders already carry `reduce_only=True` and need no name-based exemption from this check.

The auditor checks submission timing, entry membership, stop protection throughout the replay and reported account
economics, the same way for every strategy, reading the native reports as they are. Paper's seal audit (a live clock) also
checks the reports' identities and links and reconciles the order, fill, position and account reports with each other; a
research replay trusts Nautilus's reports and does not (ceremony audit C1). It first
reconciles the order event history with the orders and fills reports, then applies each timestamp's
events together and reads, per strategy and instrument, the position and its stop coverage
(`engine.protection`, each order's native status rebuilt from its events: a triggered stop covers only by filling). A
position larger than that for longer than one one-minute bar fails the run; `audit.json` lists each
such interval in `uncovered_intervals` with its start, end, quantities, the orders filled into the
position and the stops whose end uncovered it. A source declaring `USES_STOP_LOSS` other than `True` is
refused at load (`STOP_LOSS_REQUIRED`).
Shortfalls lasting at most one minute are neither refused nor listed; passing this audit does not
prove continuous protection. This stop-coverage threshold is separate from the entry cutoff, which
has no one-bar tolerance. Partial-fill quantities already reconcile through native events and
reports; the source restores protection from the actual native position minus working stop coverage.

Prices are held to the market and the account (`engine.audit_prices`, #5182). No replay fill may be better than the
market the runner records beside it in `fill_volumes.csv` (`price_low` and `price_high`: in bars execution the low and
high of the last execution bar stamped at or before the fill, in quotes execution the lowest bid and highest ask
of the last quote before its nanosecond and every quote at it, since a trade burst keeps several):
a buy below the low or a sell above the high is `FILL_BEYOND_MARKET` (the engine's own `EXPIRATION-` fill at a
priced termination takes the settlement price and is exempt). Worse prices pass, since the fill model gives
them (a resting limit fills at its own price when a bar gaps through it, a market remainder a tick past the bar),
except a limit-priced fill past the other side of the market at a price not its own limit: that is a level the minute
never traded, kept from an earlier one (#5317), and is `FILL_BEYOND_MARKET` too; on
the working copies measured in December 2026 about a fifth of the fills were worse than their bar and none better. A
working reduce-only stop whose unfilled quantity, from its side's average open price to its trigger, would lose more
than the account balance then is `STOP_BEYOND_ACCOUNT`: it protects nothing the account still has (a position takes
its opening order's side, and a nanosecond's opening fills apply before its reducing ones). A replay that ends
with positions open must value exactly those in its last `exposures.csv.gz` rows, each unrealized PnL its notional
less its quantity at the average open price, and its final equity is that balance plus their unrealized PnL
(`OPEN_EQUITY_MISMATCH`). Funding stays reconciled to the account in Paper's seal audit and is not recomputed from rates: the engine settles
it, and no measured run had a funding settlement at the stamp of a fill.

In bars execution a limit-priced order's fills at one timestamp may not exceed four quarters of its bar's
`fill_volumes.csv` volume, each rounded up to the size step (`FILL_ABOVE_BAR_VOLUME`): with consumed liquidity on, a
level once taken is not offered again at that stamp. Without it the venue matches a resting order again after every
command at the stamp, and those fills come from the source's own order traffic, not the market (#5209). Market-priced orders are not
held to it (their remainder fills a tick worse).

The auditor (`python -m engine.audit --run REPORTS --output FILE`) exits 0 when the run passes, 1
with findings (the result is written) and 2 without auditing when a report or the event history is
missing or the summary is unreadable. It reads the coverage receipt `input-coverage.json` from the
report directory's parent: the entry-membership audit requires it even without lifecycle events;
missing membership must not become unrestricted permission. With the receipt, `load.lifecycle_events` rebuilds the window's terminations from the
exported episodes and checks them against the native counts (an episode needs the lifecycle bundle unless it is a
derived one, `load.derived_instruments`: the contract's one piece, stopped by one CLOSE status at the close of its last
exported bar or resumed after a halt, or numbered pieces in time order, each but the last so stopped); before each termination without a
settlement price (a CLOSE status with no `InstrumentClose`) every native position of the contract
must be flat and every order filled or ended (`POSITION_OPEN_AT_TERMINATION`,
`ORDER_OPEN_AT_TERMINATION`, one finding per order); an order created at or after any termination is
`LATE_ORDER_EVENT` (the engine's own `EXPIRATION-` orders at a settlement excepted). A settlement price
is the engine's own settlement and reconciles like any fill; a CLOSE status at or before it closes
the market. A contract whose bars stop more than 60 minutes before the window's end and before its
termination (or without one) is `DATA_ENDS_WITHOUT_TERMINATION`; one terminated at or before the window's start,
or listed at or after its end by its episode, has no bar to check. Every finding starts with a code of
`audit.FINDINGS` followed by its locating detail; the ledger rebuilds the same events with the same
function at ingest.

A strategy constructor, callback, callback registered on the clock (`set_timer`, `set_timer_ns`,
`set_timer_zoned`, `set_time_alert`, `set_time_alert_ns`, `register_default_handler`), `replay_diagnostics` or
`replay_integrity_findings` that raises leaves a structured receipt in `runtime_failures.jsonl` before
the exception goes on; the runner then exits nonzero even when the engine caught the exception and
finished. So does any exception that ends the runner before its verdict, with its stage
(`execution_binding`, `load`, `inputs`, `replay`, `reports`) and, for a refusal, its code. Each line
(`runtime-failure`) is one distinct (exception type, stage, instrument, message) with `count` and
the first `traceback`; message and traceback are clipped, and after 100 distinct records further new
ones are counted in one `receipt_overflow` record, so a callback failing on every bar stays one line.
The file is rewritten when a record is new or its count reaches a power of two, and once more when
the runner ends. Without a failure the file is not written.

The auditor does not prove a source's signal clock, order geometry, staged-exit races or other
source-specific invariants. Native order events prove submission and fill times, but cannot
independently prove when an arbitrary strategy decided; a self-reported decision timestamp is not
an independent audit. Source contracts, native precheck evidence and independent source review
continue to cover causal clocks. Source-specific integrity checks and native probes provide evidence
for their stated properties before those properties are claimed.

The fingerprint stage (`python -m engine.compare`) reads the reports and writes only
`fingerprint.json`: per table (orders, fills, positions, account, returns, order events, exposures,
fill volumes) the row count and a whole-table hash, after renumbering the random event and
snapshot UUIDs by first appearance (trade IDs are derived, and kept) and sorting every table by all its columns; the account,
returns and exposures files also carry their byte hash. The execution capture keeps the hash of the
whole file; the run row keeps the fingerprint itself. A formal replay executes once and seals its
fingerprint after the independent audit; sealing alone does not verify repeatability. Native detail
is regenerated on demand by `replay reproduce`, restoring the sealed execution environment and, for
quotes, both margin rates. A run without a fingerprint is stored invalid (`FINGERPRINT_MISSING`), and a sealed run is
reproduced only when they match. `engine/compare.py` is part of the runtime identity
(`RUNTIME_SOURCE_PATHS`), so a freeze or confirmation checks its bytes against the image's revision.
There is no automatic second execution on the first use of an order mechanism. Repeated execution
under one identity checks repeatability for the scenarios exercised; changes to execution mechanisms
need relevant engineering scenarios, and behavior-preserving changes use the paired acceptance below.
Neither result establishes consistency for untested sources, windows or hosts.

## Paired acceptance

A change that should preserve behavior (strategy refactor, runner, data adaptation, dependency or
Nautilus) is accepted by paired native replays of the same source, inputs, window and account: the reference in
the current main image, the candidate in the pull request's image (a research change to a strategy
follows the `research-round` skill instead). Run a BTC/ETH pilot of each
affected source, then the full instrument set. `replay explore` trades inside an open line's development
period and a temporary ledger has no line, so open one there first: publish the source, precheck it over at
most 7 trading days (`PRECHECK-ARGS`), record a review of that precheck and select the line. `items.json`
holds `api`, `causal`, `activity` and `readiness`, each
`{"status": "passed", "note": "paired-acceptance fixture, not a review"}`; `line select` returns the
development period every trading window here lies in:

```bash
LEDGER=$(uv run --frozen python -m cli.main ledger temp | jq -r .profile)  # never the active ledger
uv run --frozen python -m cli.main candidate publish --ledger "$LEDGER" \
  --file "$STRATEGY_WORKDIR/strategy.py" --strategy-id acceptance --entry-class ENTRY-CLASS \
  --description "paired-acceptance fixture"
uv run --frozen python -m cli.main replay precheck --ledger "$LEDGER" --market-day head \
  --candidate acceptance@1 --runtime ghcr.io/qoeop/trade-runtime:main \
  --output "$STRATEGY_WORKDIR/precheck" -- PRECHECK-ARGS > "$STRATEGY_WORKDIR/precheck.json"
uv run --frozen python -m cli.main source review --ledger "$LEDGER" --candidate acceptance@1 \
  --runtime "$(jq -r .image_ref "$STRATEGY_WORKDIR/precheck.json")" \
  --trial-id "$(jq -r .trial_id "$STRATEGY_WORKDIR/precheck.json")" --verdict passed \
  --brief-code "$(sed -n 's/.*--brief-code \([0-9a-f]*\).*/\1/p' "$STRATEGY_WORKDIR/precheck/review/brief.md")" \
  --items "$STRATEGY_WORKDIR/items.json" --reviewer paired-acceptance
uv run --frozen python -m cli.main line select --ledger "$LEDGER" --start acceptance@1 --slug paired-acceptance
uv run --frozen python -m cli.main replay explore --ledger "$LEDGER" --line paired-acceptance \
  --runtime ghcr.io/qoeop/trade-runtime:main \
  --strategy-file "$STRATEGY_WORKDIR/strategy.py" --strategy-class ENTRY-CLASS \
  --output "$STRATEGY_WORKDIR/reference" -- RUNNER-ARGS
uv run --frozen python -m cli.main replay explore --ledger "$LEDGER" --line paired-acceptance \
  --runtime ghcr.io/qoeop/trade-runtime:pr-N \
  --strategy-file "$STRATEGY_WORKDIR/strategy.py" --strategy-class ENTRY-CLASS \
  --output "$STRATEGY_WORKDIR/candidate" -- RUNNER-ARGS
uv run --frozen python -m engine.compare_reports \
  "$STRATEGY_WORKDIR/reference/reports" "$STRATEGY_WORKDIR/candidate/reports"
uv run --frozen python -m cli.main ledger service stop --ledger "$LEDGER"
```

The comparator pairs orders, fills and positions by content: client order IDs are fresh UUIDs every
run and HEDGING position IDs depend on the runner, so it masks every UUID, leaves out position and
venue order IDs and sorts each table by its remaining columns; the account and returns stay strict.
The order event history, exposures and fill volumes must have equal semantic fingerprints
(`engine.compare`, the replay's seal), which keep position IDs: a runner change that only renumbers
HEDGING positions fails there.
When the contract changes, the source must accept both constructors, and the reference runs from a
checkout of the reference commit, whose `replay explore` passes that runner its own arguments. Inspect orders, fills, positions, fees, funding
adjustments, account rows, returns and per-coin diagnostics, plus each run's audit. A clean exit is
not parity. Brackets, OTO children and other order lists, whose native handling changed between
Nautilus releases, are refused (`FORBIDDEN_ORDER_APIS` in `engine/source_check.py` and `engine/order_rules.py`), so no
run reaches them.

## History

`runtime.image` knows only `replay-contract@v8` (`engine.config.RUNTIME_CONTRACT`); no image or seal of an earlier contract is read
or executed.

## Recovery boundaries

A stored run holds the revision's source, resolved configuration, observed runtime identity, input
identity (market, market day, pool rule and contracts) and the hashes and semantic fingerprint
of the native reports, in the research ledger and its `dolt_backup` copy. It does not hold the image or the exported Catalogs: full replay
recovery needs the image (pull its digest from GHCR) and the market day, which a new export
turns into the same Catalogs. Historical local custody addresses are not product dependency paths.

Upgrading Nautilus starts with the paired acceptance above. The exported Catalogs follow the pinned
Catalog format (decimal128 prices and sizes, UTC timestamp columns); the pinned release has no Python
writer for funding updates, so the exporter writes those in the Catalog's own layout
(`data/funding_rates/`). `uv.lock` is part of the export cache key, so a new pin never reuses an old
export.
