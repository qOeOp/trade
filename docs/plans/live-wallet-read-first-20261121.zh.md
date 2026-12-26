# Live：先读钱包，再要回放证据（G-69，2026-11-21）

> 2026-12-26 精简；原文：[live-wallet-read-first-20261121.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/live-wallet-read-first-20261121.zh.md)

状态：已实施（0.5.0：账户检查不再等回放证据，启动以 `LIVE_EVIDENCE_MISSING` 拒绝，见 CHANGELOG 0.5.0 与 `live/runs.py`、`engine/live_venue.py`，2026-12-14 核对）。

- 2026-11-21 决定（用户委托「需要我定的部份最后也是一样由你决定按推荐做」，协调者按推荐选方案一）：`LIVE_EVIDENCE_MISSING` 从准备（`prepare`）移到启动（`Start`，即 `run`），账户检查在没有回放证据时也能只读读出钱包余额并显示；启动与任何建立交易运行的路径仍以同一代码拒绝，其他准入检查不动。方案二（另开一条凭据读取路径）不做。
