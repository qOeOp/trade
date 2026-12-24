# Causal clock

- Replay, Paper and Live serve 1-minute LAST bars (`{instrument_id}-1-MINUTE-LAST-EXTERNAL`), MARK
  updates and funding updates, never quotes, books or `subscribe_index_prices` (`SUBSCRIPTION_OUTSIDE_CONTRACT`);
  trades, metrics, klines' taker buys, the premium index and the index price need their runner arguments
  and have arrival times of their own ([trades-metrics.md](trades-metrics.md)). For a period `WARMUP` declares (3, 5,
  15, 30 MINUTE; 1, 2, 4, 6, 8, 12 HOUR; 1 DAY) subscribe to Binance's own klines,
  `{instrument_id}-<N>-<UNIT>-LAST-EXTERNAL`, the warm-up history's type; native `INTERNAL`
  aggregation is refused. Every bar is stamped 1 ms before its bucket ends: `ts_event // period`
  is its bucket.
- At a bucket's close replay, Paper and Live hand a contract's minute bar, then its klines closing
  with it, the shorter first, then the timers, funding, metrics, premium index and index price due then: Paper and Live hold
  what is due at a close until its bars are handed, so no timer runs before its minute's bar. Their
  `clock.timestamp_ns()` is the wall clock, so `now + 300 s` lands on either side of the bar it
  means. Set a cancel timer between bars, 30 s after the minute the last bar that may fill ends,
  found from a bar's `ts_event`, not from `now`.
- Every input used to decide whether, how much or at what price to submit (signals, quantity
  inputs, specification-check prices, equity and account state included) must come from a
  completed event strictly earlier than submission; in replay a timestamp's MARK arrives before its
  bar, so read equity at the earlier decision event. `portfolio.equity` read while any position is open
  can differ between replay and Paper (its MARKs, other contracts' same-minute fills), and one other size makes
  Live refuse the Paper run: size from the `candidate_new` scaffold's `equity(bar.ts_event)` instead (no fill
  of that close, positions at the one-minute LAST close before it, so strictly earlier), every instance
  subscribed to its one-minute LAST bars. Paper's account books no funding, so even this differs after a
  settlement with a position open. Trace each input's timestamp; guarding the
  signal timestamp alone does not establish this. Submit on a later event so fills
  cannot share the input bar's close. When a rule reads a prior-bar indicator, update it after the decision.
  Do not delay required protection or termination actions with a blanket bar gate.
- `on_start` runs at the instance's `trade_start_ns`, later when its listing or history is. The
  independent audit also checks native `OrderSubmitted` / `OrderEmulated.ts_event` against that
  runner-owned start; an early submission makes the entire run invalid, even without fills.
- Decide only on converged indicators. A recursive average with smoothing α keeps (1−α)^k of its
  seed after k inputs; at one period, when Nautilus sets `initialized`, that is about 14% for an
  EMA (α = 2/(n+1)) and 37% for a Wilder average (α = 1/n; Nautilus's default ATR). Gate decisions
  on the source's own input count until the seed weighs under 1% (about 2.5 periods for an EMA,
  5 for a Wilder average), counted from the instance's first input, so a short history and a
  cold Live start are covered too. Indicators with a fixed window
  (SMA, highest high) are exact once the window is full. A path-dependent state rebuilt from the
  first input (swing points, a trend state machine) is ready only at the input count from which two
  different warm-up starts give the same state; gate decisions on that count.
- Keep state bounded and update it per input: hold histories (bars, swing points, levels) in a
  `deque(maxlen=...)` or prune them past the longest lookback, and never rescan the whole history,
  every order or every plan on each bar, which makes replay time grow faster than the window: ask
  the cache for the few needed (`cache.orders_open(instrument_id=..., side=...)`) or keep them
  current from order events. Before keeping a source whose replay runs well slower than the line's
  earlier ones on the same window, time its handlers in a workspace copy on a `ledger_temp` precheck and
  fix the slow one.
