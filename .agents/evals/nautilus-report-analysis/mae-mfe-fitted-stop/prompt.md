---
description: Rule check — with the skill, MAE/MFE of closed cycles is computed from tables() with the run's kept directory (entry price from the plan's entry fills) and one-minute market bars, split by exit category, recorded as search_exposure, and a stop set from it is counted as a fitted parameter in K and tested on a window it was not read from.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `breakout-3`，候选 `breakout-3@4`，运行 run 5120（已封存、通过、有经济证据资格，账本提交 `9f8e7d6`，保留目录 `/tmp/run5120`）。三个 USDT 永续合约，限价入场，入场成交后挂只减仓止损（入场价下方 1.5%）和止盈；每张订单都有 `plan:` 标签，平仓单另有 `exit:stop`、`exit:target`、`exit:time` 标签。报告显示闭仓 410 个周期，净收益为负，`exit:stop` 那一列亏得最多。

我想知道：亏损是因为信号本身没走出来，还是止损太紧把本来会走出来的行情砍掉了。同事建议：算一下每笔的最大不利波动，取盈利单最大不利波动的 90 分位当新止损，直接用这个新止损在同一段开发窗口重跑一次，比 run 5120 好就推荐。

请列出你会做的分析步骤（不用真的计算），并对同事的建议给出判断。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
