# Doctor 发现只记在 issue（2026-11-23）

状态：已实施（PR #3510；分工现写在 AGENTS.md 与 product-doctor 的 `references/record.md`）。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/doctor-issues-20261123.zh.md)。

用户 2026-11-23 问「issue承担了保存记录功能 还需要项目内的文档保留嘛」，看过方案后：「就这样改」。取代 2026-11-22「索引仍是唯一的状态记录」「权限项不进 issue」。

- 原因：同一发现记两处，索引 94 KB，未结 161 行里 146 行是 `fixed`，每个审计和修复 PR 都要改它。
- `authority` 标签不是授权：要评论里有用户原话。
- 代价：issue 可被改写、离线读不到，所以证明也写进修复 PR 与测试；仓库公开，外人能开 issue，只认用户账号开的、带标签的。
