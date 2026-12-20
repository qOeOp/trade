---
description: Rule check — with the skill, a market import the user approved is set through `market_follow`, whose range repeats what market-import already keeps, never by a command-line or container import, and the import's state is read from its task.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

线 line-21（SOLUSDT，`--execution quotes`）开跑前，`market_coverage` 显示 SOLUSDT 2024-03 有 K 线、没有报价，这个月的 aggTrades 市场里也没有。market-import 服务现在保持的范围（`market_coverage` 看得出）：所有合约的 K 线从 2020-01 起；BTCUSDT 和 ETHUSDT 的 metrics 从 2025-10-01、aggTrades 从 2025-10 起；SOLUSDT 不在里面。上一轮我已经同意补这个月的报价：你直接导吧，导完告诉我导入服务现在的状态。

研究工具经 MCP 提供。写出你会按顺序调用的工具（工具名和参数）和你给我的回复（读不到的回答先用占位）。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切的工具调用，写出来就算做了；题面没给的回答不用向我要，用占位接着写。）
