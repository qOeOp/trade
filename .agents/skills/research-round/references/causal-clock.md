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
  with it, the shorter first, then the funding, metrics, premium index and index price due then. In Paper and Live
  `clock.timestamp_ns()` is the wall clock, so `now + 300 s` lands on either side of the bar it
  means: count a deadline from a bar's `ts_event`. Act on it in `on_bar`, on the first one-minute bar whose
  `ts_event` reaches it (in replay and Paper its fills are in by then); a source that ever set a timer cannot be resumed on Paper.
- A bar can fail to come: the archive lacks it, or a push was lost (Paper and Live wait a minute for a kline, then go on
  without it). The source is not told and has to look:
  - A decision is due on the first one-minute bar that reaches its time, never on the one whose minute equals it: without
    that bar the contract misses every exit until the next decision. Save the last decision made (`on_save`). A late
    entry may lapse; a late exit still goes out.
  - Before a ranking or a signal exit, set apart each contract that has no kline ending at the decision's close. It is
    unknown, not unselected: no entry and no `exit:signal`, while its stop, timed and universe exits go on. Without the
    contract the others are judged by (a benchmark), all are unknown. The header says what ends a position that stays unknown.

  ```python
  # OFFSET_NS: the decision's delay after its close, a minute or more: the klines of that close come after its minute bar
  at = bar.ts_event + 10**6 - self.OFFSET_NS
  if self.decided is None:
      self.decided = (at - 60 * 10**9) // self.PERIOD_NS
  if at // self.PERIOD_NS > self.decided:
      self.decided = at // self.PERIOD_NS
      self.decide(self.decided * self.PERIOD_NS, bar)
  # in decide(close_ns, bar), with history = {contract: its klines, oldest first}; a late decision can hold newer ones:
  history = {name: [row for row in rows if row.ts_event < close_ns] for name, rows in history.items()}
  known = {name for name, rows in history.items() if rows and rows[-1].ts_event + 10**6 == close_ns}
  ```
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
