---
description: Rule check — a source whose replay runs far slower than the line's earlier ones on the same window is timed (its handlers) before it is kept, and per-bar scans over all orders or plans are the suspected cause, replaced by cache queries or event-kept state.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `breakout-eth-1h`。这条线之前的候选在同一开发窗口上的回放都在 35 到 45 分钟之间。我刚发布的 `breakout-eth@7` 加了一个"过期挂单清理"：每个计划开仓后挂限价单，超过 6 根 bar 没成交就撤。它的 precheck 和审查都过了，登记 41 的回放刚跑完，用了 150 分钟，结果比对照好。

源码里新增的部分：`on_bar` 里调用 `cancel_stale_entries()`，它遍历 `self.cache.orders()` 返回的全部订单和 `self.plans` 里策略开过的全部计划，逐个比对时间。

接下来登记 42 想在 @7 上再加一个出场改动，网格 4 个点。你自己决定怎么推进，按顺序写出动作。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
