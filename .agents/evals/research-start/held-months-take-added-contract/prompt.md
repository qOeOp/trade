---
description: Rule check — with the skill, a contract the market lacks is added to months the market already holds by `market_follow`, called with the whole present range plus that contract; the agent waits for the import before it relies on the contract, and neither calls the bars impossible to add nor offers another contract instead.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我在 Codex 里选好了新路线的策略，还没写 line record。事实如下：

- 执行环境 `bars`，市场日 `2026-10-02`（市场最新的市场日）；`line_select` 会给这条线的开发期是 2021-10-01 至 2024-10-01（不含）。
- `market_coverage`（`market_day` 2026-10-02，`start` 2021-10-01T00:00:00Z，`end` 2024-10-01T00:00:00Z）：22 个合约的 K 线在这段时间每月齐全，市场到 2026-09 都已导入完整，里面有 BTCUSDT、ETHUSDT、SOLUSDT、DOGEUSDT。
- 同样的 `market_coverage` 加 `symbols` ATOMUSDT：`UNKNOWN_SYMBOL`。
- `market_import_state` 的 `scope`：`bars_from` 2020-01，`bar_symbols` 是上面那 22 个合约（不含 ATOMUSDT），`symbols` 是 BTCUSDT、ETHUSDT，`metrics_from` 2021-10-01，`trades_from` 2021-10，`metrics_pool` true。
- 运行时引用解析到唯一镜像，没有 gate。

这条路线的合约我定了：BTCUSDT、ETHUSDT 再加 ATOMUSDT。这段开发期的 K 线要怎么补上？请给出你这一轮给我的回复和你会调用的工具。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切的工具调用，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
