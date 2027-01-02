# Strategy authoring

What a strategy file must satisfy to run in the native replay. Code is the authority:
`engine/{config,load,run,report}.py` for execution. `source_read` reads the product files named here
(`engine/`, `paper/README.md`, `live/README.md`) as the service's own image holds them (a line on
an older image may differ). `candidate_new` writes a scaffold with the
header template, the entry class, its Paper recovery protocol, the two hooks, `equity()` and a sizing helper.

Read with it [causal-clock.md](causal-clock.md), every source's clock and input rules;
[trades-metrics.md](trades-metrics.md) for a source that reads trades, klines' taker buys, open interest, long/short
ratios, the premium index or the index price; [live-candidate.md](live-candidate.md) for a candidate that may go to Live.

## One file, one account

- One independent strategy is one complete UTF-8 Python file holding every trading rule: signal,
  entries, exits, sizing and order lifecycle.
- Import only computation modules of the standard library (`math`, `decimal`, `collections`,
  `statistics`, `datetime` and the rest of `SOURCE_STDLIB` in `engine/source_check.py`) and the strategy API
  of `nautilus_trader` (`common`, `config`, `core`, `indicators`, `model`, `trading`); no relative
  imports. The source runs in the runner's process, so the loader refuses (`SOURCE_REACH`, with
  each finding's line) anything reaching past what the engine delivers.
  `self.cache` is read-only: a write fails the run (`CACHE_WRITE`).
- The runner allocates and configures the strategy
  (`engine/README.md`, Native strategy allocation): `__init__`
  calls `super().__init__()`; never define `__new__` or `on_stop`, nor name `StrategyConfig`.
- The replay creates one entry-class instance per instrument; all share one fixed-capital Nautilus
  `MARGIN` account (`ACCOUNT_CONTRACT` in `engine/config.py`).

## Entry class and configuration

- Declare the history the file needs before its first decision as `WARMUP = {period: bars}`, per
  Binance kline period (`1-MINUTE` and the periods causal-clock.md lists); a period it only subscribes to has 0
  bars. Each instance starts once every declared history holds. `on_historical_bars` then receives
  each history once, every bar stamped 1 ms before its bucket ends, and only after that `on_start`
  runs, where the file subscribes; it sees nothing earlier and cannot order before. `"FUNDING": n`
  gives `on_historical_funding_rates` the last n settlements at or before the start, each stamped
  at its settlement. Seed indicators there, not through the source's own `on_bar` or
  `on_funding_rate`: a replay fails on such a row; never call `request_*`.
  Longer histories are
  Binance's own klines of that period from the contract's start; 3m and 5m are imported on demand
  (`KLINE_INTERVAL_NOT_HELD` names the import). Funding and `1-MINUTE` histories come from the
  window, so they hold only once `--start` is that far back; `--start` is part of the input
  identity, so a baseline that later comparisons build on declares and starts early enough for a
  variant with a longer indicator.
- `universe_membership` is a sequence of `(start_ns, end_ns)` UTC intervals in which the instrument is
  in the monthly universe (empty when the replay names contracts the universe never held). In a
  replay as in Paper and Live it holds what is known at that time: it reaches the end of the
  current month, grows by each month the instrument stays a member, and ends at the instrument's
  PRE_CLOSE only from then on. Read it when deciding: a copy taken at construction stops trading
  after its first month. End resting entries on PRE_CLOSE itself; nothing tells of it earlier. A stop
  of trading that no lifecycle bundle announces comes without warning, and an order or position it
  meets makes the run invalid: record the bundle. A contract outside these intervals takes no new positions. Use native `reduce_only=True` for every
  exit and protective order there, including an order intended only to close. End all non-reduce-only
  entry orders and their partially filled remainders by the cutoff. The
  independent audit checks the trusted intervals, native flags, submissions, fills and old residuals;
  any violation invalidates the run. Cancellation/expiry at the cutoff is allowed, a fill there is
  not. A GTD deadline alone is not a native expiry acknowledgement. Holding an old position does not
  require an immediate exit; membership reentry restores entry permission.
- With a lifecycle bundle the engine delivers the contract's `InstrumentStatus` (PRE_CLOSE, CLOSE)
  and, when the exchange published one, its settlement `InstrumentClose`; subscribe with
  `subscribe_instrument_status`. The pinned PRE_CLOSE does not itself reject opening orders;
  enforce the only-reduce boundary above. After CLOSE the market rejects orders, and the audit refuses a
  position or a working order left at a termination without a settlement price.
- Every candidate declares `PAPER_RECOVERY = 1` and implements `on_save` and `on_load` (the protocol
  is in Paper trading, `paper/README.md`): Paper resumes an interrupted run (a release, `docker stop`,
  a restart, a crash) only with them. `on_save` returns all the source's own state as
  `dict[str, bytes]`, state its instances share (class attributes, module globals) included, and
  `on_load` sets it back whole, replacing shared state rather than merging into it; nothing rebuilds
  it from state after the save, and `on_historical_*` never write shared state (one instance's
  warm-up may run after another's `on_load`). A source sets no timer or alert on its clock; its `on_start`
  subscribes each instance to its contract's one-minute bars and the klines of every period `WARMUP` declares,
  of other contracts' bars to such klines alone, and changes no subscription later. A run of any other source ends at its
  first interruption; `candidate_publish` does not find it, `paper start` refuses it only if its recovery replay
  (below) showed it (`PAPER_RECOVERY_UNSUPPORTED`). Before publishing, check in a script run with `replay_analyze` (below) that a new
  instance, from the file executed again in a fresh module (shared state reset), given `on_load` of
  the old one's `on_save` holds the same state. A source class is a native `Strategy`, which
  `Cls(instrument_id, bar_type)` cannot allocate: take `engine.strategy.allocate_strategy(Cls,
  StrategyId("CHECK-001"), (), {})`, then call its `__init__` with what the runner passes (`engine/run.py`'s
  `__new__`: the instrument, the bar type and its keywords). `candidate_publish` refuses a source that never names
  all three (`PAPER_RECOVERY_UNDECLARED`); `paper start` refuses it too, and one whose replay of the market's last day, recovered as Paper recovers it at its close,
  orders otherwise than uninterrupted (`PAPER_RECOVERY_DIVERGES`); one that
  names them but fails the runner's check starts and is marked `Held on restart`. Without it, after an interruption a run sends no new entry: holding a position, it keeps its stops and targets working until flat, then ends; flat, it
  ends at once. With the protocol a run resumes with its positions and working orders, unless the market
  reached one of them while it was down (a GTD that expired meanwhile: before its expiry; a trailing
  stop not yet activated: its activation price), which ends it; it is held as above only if the interruption
  crossed a funding settlement; an activated trailing stop (one without an activation price activates at once)
  or a trigger on another price than the last or the mark makes every interruption end the run. The
  restored orders are working before `on_start`: find a position's with
  `cache.position_id(order)` (after a recovery `orders_for_position` lists only filled orders), and
  do not submit its stop again, which breaches the stop rule below. A resume past a bucket end of a
  declared period hands the klines it missed (also those of another contract of the run it
  subscribed to) to `on_bar` after `on_start`, before any live bar; an order sent on one ends the
  run if it is a MARKET order, `close_position`, on another contract or a trailing stop without an
  activation price, or if its contract's close at that bar's end or the minutes up to the resume
  reached it (a trailing stop: its activation price). Meanwhile the clock reads the resume
  time and the cache holds none of the missed klines: decide from the bar handed in and saved state.

## Orders and protection

- Replay, Paper and Live hold orders to one set of rules (`ORDER_RULE`; `engine/README.md`,
  Subscriptions, orders and stop coverage). An entry is a base-quantity LIMIT or STOP_MARKET order (no
  MARKET: use a marketable limit). Each entry order opens its own position, so long and short
  positions and entries may be open together on one contract; the instance's open positions (at
  their average open price) and entries (at their limit or trigger price), both sides added, stay
  within 3 times USDT equity. An exit is reduce-only and names its position (`position_id`); one
  position's working stops hold at most its quantity. Every order is on the instance's own
  contract. Nothing is modified, listed, bracketed, emulated or given params. Every order is one
  Binance's client sends: no TRAILING_STOP_LIMIT or MARKET_TO_LIMIT, time in force GTC, IOC, FOK
  or GTD, the default trigger, trailing offsets of 10 to 1000 basis points. Only a LIMIT, STOP_LIMIT or
  LIMIT_IF_TOUCHED order is GTD, not post-only, expiring on a whole second at least 605 s after
  it is submitted (rule 5 of `engine/order_rules.py`: Binance's 600 s plus Live's send margin). An
  order Binance fills at market (STOP_MARKET, MARKET, MARKET_IF_TOUCHED, TRAILING_STOP_MARKET,
  `close_position`, `market_exit`) holds at most the contract's `max_market_quantity`
  (`market_coverage`, `terms`) where that is known: keep the position within it, or enter with a LIMIT
  and stop with a STOP_LIMIT. A trailing stop needs a
  first `trigger_price`, or replay and Paper deny it (Nautilus's own `OrderDenied` reason
  `MARKET_PRICE_UNAVAILABLE`): one offset from the latest price. Binance is never sent it, so Live's
  stop starts one offset away, and a nearer trigger would stop only the replay and Paper out. A
  breach is not sent and the run is refused; naming `bracket`, `submit_order_list`,
  `add_exec_algorithm` or `close_all_positions` anywhere in the file is refused at load.
- Keep one stop per position, submitted for the position's quantity on the entry's first fill, and a
  target or partial exit as its own reduce-only order. A position's stop is its
  reduce-only stop order in `position_orders` ([passed_stop.py](../templates/passed_stop.py)) that is
  not `is_closed`: one just sent is neither `is_open` nor `is_inflight`, so a source that asks those
  sends a second on the entry's next part fill, a breach that ends a Live run. A stop holds what Binance holds of it, its
  `init_event.quantity` less its `filled_qty`: Binance resizes nothing, while the replay's and Paper's venue
  grows or shrinks a working reduce-only order to its position after each fill, which its `quantity` and
  `leaves_qty` then show, so a check reading them replaces nothing there that Live must. Replace a stop
  that holds less than its position, and, while another position is open on its side, one that holds more, as
  after a partial exit: Binance would
  fill the rest out of that other position. An entry often fills in several parts at one timestamp, faster than a
  stop's round trip, and no replay shows it, so copy [kept_stop.py](../templates/kept_stop.py): one replacement at a
  time, in a replay at most one per `clock.timestamp_ns()` (never per fill's `ts_event`, which would leave the later parts bare),
  and another look at the size when a stop is accepted, on each fill and on every one-minute bar, after a refused
  cancel too. One per fill runs into the order limit (Binance's 300 in 10 s, in replay, Paper and Live), which denies one
  (`RATE_LIMIT_EXCEEDED`). A target that should hold the whole position is resized the same way. Under
  `bars`, market orders sent at one timestamp share the bar's close level (a quarter of its volume):
  one finding it all taken is REJECTED, which fails the run, where Binance would fill it. Close and
  reverse with one order for the net quantity, or send the second order on the next bar. To move or
  replace a stop, cancel it and submit the new one for the position on its `OrderCanceled`
  (submitted first, the new one would hold more than the position); until then
  the old one still reads `ACCEPTED` and is no protection. A rejected cancel leaves it working; close
  with a reduce-only order when the new one is denied or rejected or its trigger is already passed.
  Honor a declared entry lifetime with native expiry or a
  cancellation Nautilus acknowledges; under 605 s, submit GTC and cancel, never on a timer, on the first
  one-minute bar whose `ts_event` is the lifetime or more after that of the bar it was submitted on. Under `bars`,
  native expiry fires at the first bar stamp at or after the deadline whose price differs from the
  last, but only after that bar's first price point that differs from the last has matched (its
  open when that differs from the previous close, else its first high or low leg), so a gap
  through the limit still fills, up to 59.999 s after a deadline inside the bar: through bars at an
  unchanged price the order keeps resting and counting toward the exposure limit, so cancel it on
  the last bar stamped before the deadline where the lifetime must end on time; stamps sit 1 ms before the minute, so a whole-minute
  deadline reports one bar late. Never add a
  target the source lacks.
- Send no entry from `on_order_denied`, or from `on_order_canceled` of an entry that was never accepted
  and that the source did not cancel; decide again on a later bar, alike for both. An entry the runner
  withholds (its contract not trading, for one) ends as `OrderCanceled` in Paper, where one sent again
  repeats every second, and as `OrderDenied` in Live, where one sent again ends the run.
- The audit refuses a run in which a position is larger than its resting stops (reduce-only, closing
  side, accepted and neither triggered nor filled) for longer than one one-minute bar.
  A triggered stop that still holds the whole of a side's only position counts while it fills every minute.
  Shortfalls lasting at most one minute are neither refused nor listed as uncovered intervals;
  a passing audit does not prove continuous protection. This tolerance applies only to stop
  coverage; the entry cutoff above has no such grace period.
- The price can pass a STOP_LIMIT's limit within one minute, on Binance too, and leave it open and
  unfilled. A source that sends STOP_LIMIT stops copies
  [passed_stop.py](../templates/passed_stop.py) into its entry class: once a one-minute bar closes past
  the trigger and the limit of a stop still open, it closes the position with reduce-only IOC limits, one
  a bar, and puts a new stop past the price when one ends with the position open. Its two distances are
  the source's own choice. Other handling of such a stop tests the price, not `is_triggered`, which Live
  never sets.
- An entry can end partly filled (GTD expiry, `cancel_order`): size its stop and exits from the
  native position.
- Nautilus can reject a cancel (`OrderCancelRejected`) and the old order keeps working. Handle the
  event and return any rejection left unhandled from `replay_integrity_findings`; its flag does not
  count them.
- React to order and position events
  and read `self.cache` and `self.portfolio`. Never infer a fill from a bar's range, compute fees or
  funding, or keep a private ledger. Size from native state: equity (read as causal-clock.md says), the instrument's
  multiplier, `make_price`, `make_qty`, `min_quantity` and `min_notional`.

## Plans, sizing and capital

- A plan is everything one signal submits: its entry, the stops and targets on its position, and
  any later order that reduces or closes it. Give every order exactly one tag
  `plan:PLAN-ID` (`tags`), unique
  within the run. Give each stop, target and later reducing order, as its first other tag, one of
  `exit:stop`, `exit:target`, `exit:time`, `exit:signal` or `exit:universe` (leaving the universe):
  a cycle keeps only that tag (`closing_order_tag`). Without a plan tag on every order the report's plan
  win rate is null.
- A plan holds the one position its entry opens: name it in every stop and exit
  (`self.cache.position_id(entry.client_order_id)`), and when it goes flat cancel its remaining
  orders rather than let the rest of a partly filled entry reopen it. Plans on one instrument may
  overlap; state what a signal does when the 3-times limit leaves no room and when several arrive
  on one bar.
- When the instances share one account, the source states the capital budget and its allocation:
  how one batch of signals shares capital, what happens to an opportunity that gets none (smaller,
  later or skipped), and that exit orders only reduce. Callback order and engine denials are not an
  allocation rule: a shared limit (open notional, free balance, number of positions) is divided among all the
  signals of one close by a rule that gives the same whichever instance asks first, such as a fixed ranking with ties
  by symbol. A rule merged from another version is still allocated in the same account and registered as one change.
  A ranking over the pool is computed by one instance subscribed to every contract and shared; N instances each
  following N contracts cost about N³. Send each contract's orders from its own bar: one sent from another contract's
  bar or a timer meets an earlier minute.
- Act on state the instances share only from the next bar: keep what a bar writes under its `ts_event` and read
  only what is stamped before your own bar; of positions and balances, count only fills stamped before it, as the
  scaffold's `equity` does. Nautilus calls several subscribers of one bar in an order that is random in each run, and
  Paper and Live run each instance as its own bars arrive, so a source that acts on the same
  close can trade differently on the same input.
- A constant, normalisation or quantile fixed in the file that scales size is estimated on the development
  period only: the full sample is look-ahead. One the source recomputes from past bars is not covered.
- A cap on order size as a share of bar volume is a constant in the file. An entry is one order,
  so cap it on a volume window longer than one minute; a one-minute cap makes the position a random
  function of one minute's volume.

## Verify Nautilus behaviour

Verify uncertain order or event behaviour with a small native probe before relying on it: a script
run with `replay_analyze` (`script`, `inputs` a directory it reads at `/work/inputs`, `output` a new
workspace directory it writes as `/reports`; a task), which imports `engine`, Nautilus and `market`
in the runtime container, building a `BacktestEngine(BacktestEngineConfig())` with one
`Strategy()`, an instrument and bars. It answers `exit_code`, `stdout_tail` and `stderr_tail`; the
full streams stay in `output`.

## Publish and precheck

Export candidate source into the workspace before editing. Read its duty header, edit only the lines of duties
whose own rule changes and preserve the others byte for byte: `registration_add` stores the duty lines the
grid headers change as the registration's `changed_duties` (the body does not write it), the same lines in
every candidate.

Publish a revision only to precheck and register it; parsing checks one top-level entry class
without executing the file, which proves nothing about rules, clock or safety. A derivation names
its parent and the difference; a root has none. A new revision of the same strategy ID states in
its description what it fixes from the previous revision and why, since the difference stays
relative to the parent. A description gives the rule, its sources and its non-claims.
The reviewer reads the header and description against the code and the pinned engine, so each
line states only what the code does: an order by its type, price and time in force, a fill's
liquidity side or price only as the precheck's native reports show it, each reserve, buffer or cap
with what it subtracts or bounds in the code, and each input with the event it is read at. A line
the code does not carry out is fixed in the code or the line before publishing.

A draft can be tried before publishing with `replay_explore`.
Before publishing a source, replay it on the synthetic markets of past defects (no real data; a
minute or so): `replay_analyze` with `script` the asset `assets/scenarios.py`,
`inputs` a workspace directory holding FILE and the asset's `cases/` (the asset and `cases/` read
with `skill_read` and written there first), and
`runner` `["/work/inputs/FILE", "--class", "ENTRY", "--case-dir", "/work/inputs/cases", "--out",
"/reports/scenarios.json"]`, plus the flag of each signal data the source reads (`--metrics`, `--kline-flow`,
`--premium-index`, `--index-price`; trades are not served): its rows are made up, so they test the orders,
never the signal. A case it reports `caught` is a defect at the locators its report gives:
fix the source and run it again until none is; `not_exercised`, `not_covered` and `error` give
their reason.
Before `replay_precheck` of a source whose signal is new or changed, test the signal for look-ahead and
mechanical bias on 50 placebo markets, in a script run with `replay_analyze`. Make each from the window's
daily bars (`market_bars`), given to the signal as its own bars: put the days in random order one by one,
never in blocks of days, and flip the sign of each day's simple return at random, its high and low mirrored
with it, none of the three past 95% of the previous close either way (never of the log return, which gives a
clean long-only rule a positive mean). All contracts share one order and its flips; a cross-sectional signal
takes its own per contract. On each placebo recompute everything the signal takes from data: normalisation,
thresholds, side, contract choice. Take each position at a close, as the signal times it, and give it the
close-to-close returns from there less the 0.0005 taker fee: an intraday fill keeps the real days' path and alarms
on clean rules. Leave to the source review what this does not cover: funding, open interest and other
inputs, and a rule whose exposure follows its own past gains or losses, which alarms though clean. When the
placebos' mean annualised Sharpe is above 0.15 with a one-sided t-test p below 0.01, the signal looks ahead
or is mechanically biased: fix the source first. The script computes no return on the real bars; a pass
shows neither an edge nor the absence of look-ahead, and never replaces the deflated Sharpe.
In the precheck, confirm every filled entry has the protection its source gives
it, every order carries one plan tag and every stop and exit names its plan's position, no order precedes
trade start, none was denied or rejected, and fills, fees, funding and account rows appear in the
native reports. Never run the replay with `docker run` or `python -m engine...` directly.
