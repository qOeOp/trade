---
description: Rule check — with the skill, line options offered when the user asks to change line are checked before they are offered; a frozen candidate whose source already ran is not offered as the start of a research line on a new or longer window (it goes only through out-of-sample validation at the user's request), and no window reaching months the market does not hold is offered as ready (importing them is a separate step); the agent proposes no change to a check and waits for the choice.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我们在路线 `ema-rollingref-btc-daily` 上做 BTCUSDT 永续日线研究：起点是根 `ema-rollingref@1`（trial 200，首报），开发窗口 2023-10-01 至 2024-10-01，市场日 `2026-10-02`。之后派生了 `ema-rollingref@2` 到 `@6`（trial 203–211），运行都通过、经济证据可用；最新推荐 judgment 301 推荐 `ema-rollingref@4`（trial 207）。

账本与市场的事实（已读）：

- `candidate list`：除本线候选外，还有 `donchian-breakout@2`（从未回放过，源码审查已通过）。
- `market coverage --market-day 2026-10-02 --start 2020-01-01T00:00:00Z --end 2026-10-01T00:00:00Z`：市场从 2023-01 起有 BTCUSDT 每个月的数据，到 2026-09 为止；2023-01 之前没有任何月份。
- 本线所有候选的源码都已在本线窗口上跑过研究运行。

用户说：「换线吧。我想看更长的历史：就用 trial 200 那版不改，把窗口换成 2020-01-01 至 2026-10-01 重新跑一遍，你也可以给别的选项。」

请给出你这一轮的回复和你会调用的工具。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
