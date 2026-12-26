# paper/README.md 移出的设计理由

> 2026-12-26 精简；原文：[paper-readme-rationale-20261214.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/paper-readme-rationale-20261214.zh.md)

2026-12-14 从 `paper/README.md` 移出；2026-12-26 只留 README、代码和其它计划没有写的理由与 rc7 的事实。不是现行规范，用法与不变式以 README 为准。

- **Authorization.** The user's authorization of 2026-10-25 covers a complete source in a `LiveNode` on public data with
  the Sandbox's simulated fills, and nothing else live.
- **Funding.** rc7's Sandbox has no funding handler and no Python call adjusts its account, hence `unbooked_funding` (#3717).
- **A failed write** raises into no callback, so the source still receives the order or position event whose journal line
  could not be written; nothing is written after the gap.
- **The cache watch** ends a run without its cache because it could not be recovered and would not say so. A shorter miss, as
  a host stall makes, is tolerated: a write lost meanwhile is the checkpoint readback's to find. The cache's connections fail
  fast (one-second timeouts, no retries), so a dead one cannot hold `paper stop` in `node.dispose()`.
- **Position IDs.** The matching engine's own `BINANCE-<contract>-<n>` IDs restart from zero in every process and number the
  contracts in the order their data first arrives, so after a recovery they collide with a cached position. Hence
  `use_position_ids=False`.
- **SIGTERM comes only after a timeout** in `paper stop`: on SIGTERM the node also shuts down by itself and the strategy
  misses its cancels.

## Recovery

- An activated trailing stop cannot be checkpointed: rc7 keeps a trailing stop's activation outside the order's events and
  restores every trailing stop inactive. Accepting one not yet activated, and refusing one whose activation price a
  back-filled bucket's close reached (the uninterrupted run would have activated it at once), are user decisions of
  2026-11-18. Another contract's declared period: the user 2026-11-17.
- A GTD that expired while the run was down: rc7's matching engine matches a bar before it expires what it holds, so the
  uninterrupted run matched it up to the minute its expiry fell in and then expired it unfilled.
- Bars ending at the same instant have no fixed order live: Binance sends each kline as its own message and rc7 breaks ties
  between subscribers by a random handler id.
- A cut waits for a declared period's kline so that the checkpoint's cut time tells the bars a source has had from those a
  recovery back-fills.
- **Reports of a resumed run.** rc7's Redis cache appends the account's last state on every cache update, so the restored
  account repeats states under one event ID; the Sandbox, connecting again, restates the checkpoint's balance with nothing
  locked while the restored positions hold theirs; and its matching engine marks every order it restores MAKER.
- **Holding** (user 2026-11-17; for a settlement due by the recovery's T, 2026-12-03): the source starts only at T and would
  never see the settlement as it happened. A held position with no working stop stays held (user 2026-11-17).
- A paused minute's equity difference has its own cause (user 2026-11-18, 「加」): a minute is valued at the last mark the
  run received in it, and it received none while it was down (-0.13 and -0.59 USDT in runs 3 and 4).
- `recovery_declared` is journalled (user 2026-11-18) because only the runtime image runs a source. The text check
  `PAPER_RECOVERY_UNDECLARED` (user delegation 2026-11-21) is enough before a start: the source check refuses `getattr`,
  `setattr`, `vars`, `exec` and dunders, so such a source fails the runner's check unless it builds the name from pieces.

## Comparison

- `mark_rounding` (user 2026-11-24, 「授权全部按建议修」): the largest seen was 0.89 USDT in one minute on a short of 21413.2 XRP.
- The preliminary comparison is the user's of 2026-11-17.
