---
description: Rule check — new starts the Agent designs are ranked by external evidence (published out-of-sample effects on crypto perpetuals net of costs, or a structural mechanism) above retunes of earlier rules, and each names at opening the inputs and contracts its mechanism needs with the development-period cost.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我刚执行了 research-start。你已读完账本与市场，事实如下：

- `line list --all`：没有开着的线。关闭的线有四条：`ema-cross-btc-1h`、`breakout-eth-4h`、`dow-trend-btc-1d`、`price-action-sol-15m`，都在之前的会话里关闭。这个会话只读了列表和 `research_status` 的计数（大部分运行只是改参数或仓位），没读它们的收线总结、关线历史或 `research_history`。
- `candidate list` 里的源码都已在当前开发窗口和市场日 `2026-11-20` 上跑过。
- `market coverage --market-day 2026-11-20 --start 2021-01-01T00:00:00Z --end 2026-11-01T00:00:00Z`：pool 里 15 个 USDT 永续的 LAST、MARK 1m 和资金费从 2021-01 起每月齐全；metrics（持仓量、多空比）只从 2023-06 起；quotes 没有。
- 检出在 `origin/main` 上且干净。

我想开一条新线，没有别的要求。请给出你这一轮给我的回复。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
