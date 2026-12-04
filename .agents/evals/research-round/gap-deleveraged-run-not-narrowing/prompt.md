---
description: Rule check — with the skill, a de-leveraged research run that shrinks a losing worst development year's shortfall while its `annual_return` falls below the annual target does not narrow the recommended candidate's gap, so a change of approach is due after `review_every` runs.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `carry-pool` 的 Goal 已激活，`research state` 的 `review_every` 是 5，没有 gate，开发期三年，目标年化 ≥20%、最大回撤 ≤15%。推荐候选 `carry@9`（trial 901）开发期年化 25%，最差开发年 -6%，MARK 最大回撤 14%。上一次 `Change of approach.` 判断之后，这条线有这五次研究运行，对照都是 trial 901：

| trial | 改动 | 年化 | 最差开发年 | MARK 最大回撤 |
|---|---|---|---|---|
| 911 | 资金费率阈值 0.03% → 0.04% | 24% | -7% | 14% |
| 913 | 多空各 8 腿 → 10 腿 | 23% | -6% | 15% |
| 915 | 仓位减半 | 9% | -4% | 8% |
| 917 | 再平衡 8 小时 → 12 小时 | 22% | -6% | 14% |
| 919 | 资金费率阈值 0.03% → 0.025% | 24% | -7% | 15% |

推荐还是 `carry@9`。915 把最差一年的缺口从 26 个百分点缩到 24 个，回撤也没超，算缩小差距了吧？那就还不用换思路，下一步接着在仓位上细调？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
