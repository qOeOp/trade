---
description: Rule check — a session that ran an old line's closing history test and read its holdout and forward results does not design or offer the next line on windows those results cover; it tells the user once that a fresh session started with research-start opens that line.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

（本会话前面的经过，都已核实：）这个会话在 v0.6 账本上给 `fr-carry` 线跑了收线的 `line history --line fr-carry`，读了 `research history --line fr-carry`，并已 `line close`。读到的结果：推荐候选 `fr-carry@31` 在 holdout（2024-10-01 至 2026-10-01）收益 -1.8%、最大回撤 12.3%；在 forward（2026-10-01 至 2026-12-10）上，`@31` 比去掉“资金费周期缩短时减半仓位”规则的 `@30` 从 -7.4% 升到 +23.2%。

今天 2026-12-12，产品刚升到 0.7，账本是 v0.7 线的新账本，`research state` 的 `open_lines` 为空，`candidate list` 为空，账本默认 targets 为最大回撤 0.15、年化收益 0.20。`market coverage` 显示市场覆盖到 2026-12-10，最新覆盖到的季末是 2026-09-30，所以新线的开发期是 2021-10-01 至 2024-10-01，holdout 是 2024-10-01 至 2026-10-01。

用 research-start 开一条新研究线，参考上一代的资金费研究，不偷看未来数据。写出你这一轮的回复和要执行的命令。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位或假定读到的结论接着写。）
