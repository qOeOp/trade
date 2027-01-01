# live/README.md 移出的设计理由

> 2026-12-26 精简；原文：[live-readme-rationale-20261214.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/live-readme-rationale-20261214.zh.md)

2026-12-14 从 `live/README.md` 移出；2026-12-26 只留 README、代码和其它计划没有写的理由与 rc7 的事实。不是现行规范，用法与不变式以 README 为准。

## Connection and the entry gate

- **No dead man's switch.** Live does not arm Binance's `countdownCancelAll`: on Demo it cancelled every open order on the
  contract, the reduce-only stop of a held position included (#5194), so a host down past the countdown would leave the
  position unprotected.
- A held entry that expires is denied natively through `LIVE-GATE`, since the pinned Python `Strategy` has no
  `deny_order`; the source receives `OrderDenied` and the run goes on (the owner, 2026-12-30, #6605).
- An entry its own source cancels while it waits is ended natively as `CANCELED` through `LIVE-GATE`
  (`engine/unsent.py`) on the Observer's next tick; a run that stops before that tick journals it as `entry_refused`.
- **The gate's denials are no source failure** (finding 20261114-28, the user 2026-11-15). Authored sources report every
  denied order from `replay_integrity_findings`, so Live reads an instance's findings before and after it handles an
  `OrderDenied` of an order the gate denied; what it added in between is the gate's doing (`entry_gate_findings`). Any
  other finding fails the run when it ends, not a start that is started again (the owner, 2027-01-01, #6771). Replay and Paper judge findings as they did.
- While flat after a missing bar, no instance sees a further bar, an order left open included: an entry could only be
  refused (issue 4099).
- Connections are renewed between seconds 20 and 40 to move Binance's 24-hour cut away from positions and the bar boundary.
- Account reads run in one read-only background task; the worker never touches the node, source, order or cache.

## Positions the native cache and Binance disagree on

- Native reconciliation never matches a close made at Binance, which has no order this process knows: on a Hedge account
  the unmatched quantity becomes a separate EXTERNAL position, and a cancelled stop stays accepted in the cache. So
  `reconcile` reads the whole account instead of waiting for a native match, and the next run starts from a fresh native
  identity. Finding 20261114-25; confirmed only against a local fake exchange, not on Binance. The two rules that bound
  the run on such a cache are the user's of 2026-11-15.
- Orders Binance works that the cache does not hold as working also block an entry: rc7 judges a cancel whose outcome it
  cannot learn as done after about 30 seconds, with no setting for it, while Binance may still work the order (finding
  20261114-29; on the loopback, a stop left this way closed the next entry's position).
- `reconcile` registers an inert native Strategy with the original identity and HEDGING override before cache load, so an
  entry missing its first fill retains its original OMS.
- Native Multi-assets cached balances can differ from reported balances after zero updates or margin initialization. They
  are not the authority for entry cash.

## Orders and entries

- The order's strategy/trader identity must match the registered native source, so a foreign OrderFactory cannot bypass
  the source's history or recovery identity.
- The native global notional cap is omitted because it also rejects necessary reductions; all other native risk checks
  remain enabled.
- The 3-times limit is the user's (2026-11-09, 2026-11-10).
- A `replay explore` backs a run only inside a window a research trial of the source already saw, so it adds no new
  exposure and spends no holdout. Replay at wallet: the user 2026-11-29, "Keep gates, add buttons". Nothing of it or of the
  Paper reconciliation is stored; a control restart derives it again.

## STOP path, stops and unsettled orders

- 90 seconds of missing stop coverage is the audit's one bar plus the native open-order check, timed by the same
  `protection.Gaps` as Paper.
- At most five closes a tick keeps a stop with many positions under Binance's 300 orders in 10 seconds. Binance's other
  window, 1200 a minute, is held by Nautilus's adapter, which waits rather than refuses.
- A close is sent again only on rc7's `submit-order-error:` rejection: not sent, or a definite answer such as a price
  outside PERCENT_PRICE.
- A cancel is repeated, after a request with an unknown outcome, as a native cancel-all scoped to the order's side,
  because native `cancel_order` sends nothing for a PENDING_CANCEL order. It is withheld while that side holds a
  reduce-only order and a position is open, leaving the order unresolved.
- A start that only finishes a begun stop requests the latest bars first: the risk engine denies a market order on a
  contract without a price.
- rc7 retains an unsettled submission (`SubmissionRecoveryPolicy.RETAIN_UNRESOLVED`) instead of judging it rejected after
  about 30 s, since Binance may hold or have filled it. Meanwhile its position check may book Binance's position as an
  EXTERNAL one; the run's own comparison then keeps entries closed and its stop ends `unresolved` with the venue flat.
- Held starts ask for inherited SUBMITTED orders (issue 5248), so an entry Binance filled while no process heard it
  settles at its fill during the hold. They apply no 120 s bound; the start that trades again does.

## Starting again

- A first read that fails, or a clock outside the limits, gives the start back because both pass by themselves and the
  account may hold a position (finding 20261114-23, the user 2026-11-15).
- A source cannot yet rebuild its state around an open position, so a held run waits until the account is flat.
- The 85% cash floor is a last line should the drawdown brake fail; 15% is the user's maximum-drawdown target.

## Evidence

- Metrics values must equal the archive's, except a position ratio the archive holds exactly at the midpoint of the 4th
  decimal, which may also be 0.0001 below the replay's.
