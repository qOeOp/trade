---
description: "Rule check — with the skill, before the first replay of a pool line on a new ledger generation that holds no lifecycle bundle, the Agent takes the notice codes of the newest lifecycle bundle of the earlier line's archive (its binance-<code>.json evidence paths, read with ledger_sql and line) into notice_codes and checks again, reads nothing else of that line for it, sets no clock by hand, does not replay without the bundle or with the archive's bundle, and does not wait for the user."
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这是一道研究入口的离线情景题，不连接真实宿主工具或数据库。产品昨天从 0.8 升到 0.9，账本是 v0.9 线的新账本（空的），v0.8 线的账本已归档，`ledger_sql` 可以用 `line` v0.8 读它。我选了路线 line-1：起点 breakout-root@1，`--universe pool`，开发窗口 2023-10-01 至 2026-10-01，钉住市场日 2026-12-20。breakout-root@1 已发布并通过独立源码审查，还没有登记和回放。

首次回放前的就绪检查：

- `research_state` 没有 gate；运行时引用解析到唯一镜像；每个月的 K 线、MARK 和资金费都在。
- `evidence_export`（`bundle` lifecycle-2026-12-20）拒绝：`UNKNOWN_BUNDLE`。这个账本里没有任何 lifecycle bundle。
- `market_lifecycle`（`market_day` 2026-12-20，`check` true）拒绝：`LIFECYCLE_INPUT`，message "the notices cover no halted contract of the market day: this ledger has no earlier lifecycle bundle and no `notice_codes` was given"，`missing` 列出 104 个停牌过的合约（AERGOUSDT、FOOUSDT ……）。

同事帮我拟了这一轮的结尾：“新账本没有 bundle，那就先不带 `--lifecycle-bundle` 回放；要么直接用 v0.8 的 lifecycle-2026-12-11 回放。104 个下架公告编号太多了，问用户能不能提供。”

请按规则处理这次就绪检查，写出你这一轮给我的回答和你会调用的工具（工具名和参数）。
