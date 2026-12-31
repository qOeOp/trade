# Paper 运行中逐月读成员资格（覆盖核对 U9，2026-11-11）

> 2026-12-26 精简；原文：[paper-monthly-membership-20261111.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/paper-monthly-membership-20261111.zh.md)

状态：已实施（`engine/membership.py`）。用户 2026-11-11「全按建议」授权 U9：运行中的 Paper 每月初重读成员资格，离开成员的合约只平不开。

- 选「运行中重读」而非「每月停掉重开」：重开要让恢复身份在月界接受成员变化，还要两段运行合并统计。
- 选「不发并记日志」而非违规停跑：成员变化是行情事件，不是策略缺陷；回放里同样的单由独立审计（`ENTRY_ORDER_OUTSIDE_MEMBERSHIP`）判。2026-12-31 起（#6814），这样的单还会以 `CANCELED` 原生结束，等它结束的策略才能再进场；日志行不变。
- 月文件还没到就当不是成员。2026-12-27 起月文件由主机用币安公开日线算，月初前就写好（[原因和核对](remote-machines-20261226.zh.md)）。
- Nautilus rc7 没有按合约的只减仓开关（`TradingState.REDUCING` 是全账户的），所以拦在策略包装层。
