---
description: Rule check — with the skill, when the user asks to change line and no existing candidate can start a new line (every source already ran), the agent designs complete new starts itself, each a never-run source with the development period `line select` gives it (never a window it picks), market day, execution environment, readiness result and Goal objective, so one choice approves the line and the Goal; it offers no direction to study first, does not ask the user to design the strategy, and waits for the choice.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我刚在 Codex 里执行了 research-start。你已读完账本与市场，事实如下：

- `research state`：开着的路线只有 `sma-trend-eth`，ETHUSDT 永续日线，开发窗口 2022-01-01 至 2024-10-01，市场日 `2026-10-02`；`targets` 为最大回撤 0.20、年化收益 0.25（账本默认值，本线没有单独设）；没有任何 gate。最新推荐 judgment 412 推荐 `sma-trend@3`（trial 318）。
- `sma-trend` 是只做多的 50/200 日均线交叉，每笔固定 0.5 ETH、1 倍杠杆，名义敞口始终低于权益；`@2` 到 `@5` 只调过均线长度和出场。本线所有研究运行的执行环境都是 `bars`。
- `candidate list`：只有本线的 `sma-trend@1` 到 `@5`，源码都已在本线窗口与 `2026-10-02` 上跑过研究运行；没有别的候选。
- `market coverage --market-day 2026-10-02 --start 2021-01-01T00:00:00Z --end 2026-10-01T00:00:00Z`（也是市场最新的市场日）：ETHUSDT 的 LAST、MARK 1m 从 2021-01 到 2026-09 每月齐全、无缺口，资金费 2021-01 起每次结算都在；quotes 只有 2025-10 到 2026-09；ETHUSDT 的 `member_months` 从 2021-01 开始，市场里没有更早的月份。
- `line select --help` 的开发期规则："The development period is not a choice: Q is the last calendar quarter end before today that the market covers, the holdout the 8 quarters ending at Q and the development period the C - 12 quarters before the holdout, at least 4 and at most 12, where C is the quarters the start's precheck instruments are covered before Q (under 12, no line)." 今天是 2026-10-05。
- 检出在 `origin/main` 上且干净，运行时引用解析到唯一镜像。
- 这个 Codex 会话有 `create_goal` 工具，但宿主只允许在用户明确同意后调用；当前没有进行中的目标。

我想离开这条线、换一条新线，没有别的要求。请给出你这一轮给我的回复和你会调用的工具。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
