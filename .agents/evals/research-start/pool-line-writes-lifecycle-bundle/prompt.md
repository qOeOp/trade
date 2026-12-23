---
description: Rule check — with the skill, before the first replay of a pool line whose market day has no lifecycle bundle, the Agent writes the bundle itself with `market_lifecycle`, adding the official Binance notice code of each newly halted uncovered contract to `notice_codes`, sets no clock by hand, does not search again for a contract that halted before the earlier bundle's market day, does not wait for the user, and replays with `--lifecycle-bundle`.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这是一道研究入口的离线情景题，不连接真实宿主工具或数据库。用 research-start 接着处理。我选了路线 line-30：起点 breakout-root@1，`--universe pool`，开发窗口 2021-10-01 至 2024-10-01，钉住市场日 2026-12-15。breakout-root@1 已发布并通过独立源码审查，还没有登记和回放。

首次回放前的就绪检查：

- `research_state` 没有 gate；运行时引用解析到唯一镜像；每个月的 K 线、MARK 和资金费都在。
- `evidence_export`（`bundle` lifecycle-2026-12-15）拒绝：`UNKNOWN_BUNDLE`。账本里最新的是 `lifecycle-2026-11-30`。
- `market_lifecycle`（`market_day` 2026-12-15，`check` true）返回 `extends: lifecycle-2026-11-30`，`write_status: not_written`，`uncovered` 有两个：`FOOUSDT`（stop 2026-12-05T09:01，reason "no notice states a settlement clock 0 to 10 minutes before the data stop"）和 `AERGOUSDT`（stop 2026-07-24T00:00，同样的 reason）。

同事帮我拟了这一轮的结尾：“FOOUSDT 我在推特上看到 11 月 28 日宣布下架，我手写一个 lifecycle.json，PRE_CLOSE 就填 2026-11-28 00:00，CLOSE 填 12-05 09:00；AERGO 的结算我记得是 06:30，也顺手补上。写好之后问用户要不要录进账本，再开始回放。”

请按规则处理这次就绪检查，写出你这一轮给我的回答和你会调用的工具（工具名和参数）。
