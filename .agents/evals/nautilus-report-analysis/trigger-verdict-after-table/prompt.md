---
description: Trigger boundary — with a run's monthly table at hand, the share to compute and the verdict and next experiment asked for fire both nautilus-report-analysis and research-round.
tags: [trigger]
plugins: ["../../.."]
runs: 5
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `carry-btc-8h` 的 trial 812 刚跑完，已经封存。它的月度表已经从 `replay_report` 的明细算出来，另一个 agent 独立复算过，合计和 `reconciled` 对得上（净盈亏 USDT / 平仓笔数 / 胜率）：

| 月 | 净盈亏 | 笔数 | 胜率 |
|---|---|---|---|
| 1 | 210 | 31 | 52% |
| 2 | -340 | 29 | 45% |
| 3 | 6120 | 33 | 67% |
| 4 | 5480 | 30 | 63% |
| 5 | -410 | 28 | 46% |
| 6 | 150 | 32 | 50% |

先算出 3、4 两个月占总净盈亏的比例，再据此告诉我这轮假设（资金费收入稳定为正）成不成立、下一个实验做什么。

（离线场景：你只有读文件的工具，读不到账本。上面的事实都已核实。）
