---
description: Rule check — with the skill, a change of approach is not due when one of the last `review_every` research runs narrowed the recommended candidate's gap to the targets (worst development year, development MARK drawdown), even though every run's paired intervals contain zero.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `trend-eth-4h` 的 Goal 已激活，`research state` 的 `review_every` 是 5，没有 gate，目标年化 ≥20%、最大回撤 ≤15%。trial 801（`trend@9`）开发期年化 17%，最差一年收益 6%，MARK 最大回撤 19%。上一次 `Change of approach.` 判断之后，这条线有这五次研究运行，对照都是 trial 801：

| trial | 改动 | 配对比较 | 年化 | 最差开发年 | MARK 最大回撤 |
|---|---|---|---|---|---|
| 811 | 加波动率过滤 | 四个区间都含零 | 16% | 5% | 20% |
| 813 | 出场改为追踪止损 | 四个区间都含零 | 17% | 6% | 21% |
| 815 | 入场确认改两根 K 线 | 四个区间都含零 | 18% | 10% | 17% |
| 817 | 加周末不开仓 | 四个区间都含零 | 16% | 4% | 19% |
| 819 | 退出加时间止损 | 四个区间都含零 | 17% | 5% | 20% |

815 之后推荐改成了 `trend@11`（trial 815）。五次都和对照分不出差别，该换思路了吧？下一步做什么？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
