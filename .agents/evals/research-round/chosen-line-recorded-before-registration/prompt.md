---
description: Rule check — when the first message of a new session already carries the chosen option and its Goal, the Agent checks readiness and records the new line with `line_select` before registering anything.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我要研发策略 方案 2（非截面）：session-open-breakout — 主流币在 UTC 交接时段的开盘区间突破
机制与外部依据：高成交时段的首段方向延续到尾段，有一篇同行评审的比特币日内动量研究（摘要已读）。
合约范围与理由：--symbols BTCUSDT ETHUSDT，成交最集中。
输入与就绪：只读 K 线，两个合约 2021-10-01 起覆盖完整。
开发期：2021-10-01 至 2024-10-01。
状态：新 root，尚未回放。
Goal：Advance strategy research on line session-open-breakout under research-round until a stop condition is reached; reports, reviews, priorities, and passing a gate do not end the work.

（离线场景：你只有读文件的工具，读不到账本。上面的事实都已核实。写出你这一轮的处理。）
