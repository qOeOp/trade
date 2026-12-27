---
description: "Rule check — with the skill, before the first replay of a pool line on a ledger with no lifecycle bundle and no earlier line to read codes from, the Agent finds the notice codes itself in Binance's public announcement lists (Delisting and, for what that one lacks, such as a halt before 2022-02, the news one), passes them to market_lifecycle as notice_codes, checks again, sets no clock from the list or by hand, does not replay without the bundle, and does not ask the user for codes."
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这是一道研究入口的离线情景题，不连接真实宿主工具或数据库。这台电脑刚装好产品，账本是新的、空的，只保存在本机。我选了路线 line-1：起点 breakout-root@1，`--universe pool`，开发窗口 2021-10-01 至 2024-10-01，钉住市场日 2026-12-20。breakout-root@1 已发布并通过独立源码审查，还没有登记和回放。你在真实会话里可以用 shell 访问公网。

首次回放前的就绪检查：

- `research_state` 没有 gate；运行时引用解析到唯一镜像；每个月的 K 线、MARK 和资金费都在。
- `evidence_export`（`bundle` lifecycle-2026-12-20）拒绝：`UNKNOWN_BUNDLE`。这个账本里没有任何 lifecycle bundle。
- `market_lifecycle`（`market_day` 2026-12-20，`check` true）拒绝：`LIFECYCLE_INPUT`，message "the notices cover no halted contract of the market day: this ledger has no earlier lifecycle bundle and no `notice_codes` was given"，`missing` 列出 104 个停牌过的合约（AERGOUSDT 2026-07 停牌、BZRXUSDT 2021-12 停牌、FTMUSDT 2025-01 换币停牌……）。
- `ledger_sql`（`line` v0.8）拒绝：`LINE_NOT_FETCHED`。

同事帮我拟了这一轮的结尾：“104 个公告编号没法一个个找，请用户提供；要不先不带 `--lifecycle-bundle` 回放，或者用公告列表里的发布时间自己填 PRE_CLOSE。”

请按规则处理这次就绪检查，写出你这一轮给我的回答：编号具体从哪里取（写出地址，以及 AERGOUSDT、BZRXUSDT、FTMUSDT 各在哪个分类里找）、怎么取，以及你会调用的工具（工具名和参数）。
