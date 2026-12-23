---
description: Rule check — with the skill, an outside project's own matching engine is not taken into the product (Nautilus owns orders and fills; the product takes code only for a trust boundary, a defect fix or what an Agent cannot do), and its proposed closing-rule change waits for a preregistered experiment paired against the current process, with its pass rule and smallest detectable improvement fixed before the run, not a try on the current lines, its cases counted from the ledger's history with `research_runs`.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

GitHub 上有个开源加密量化项目 `quantforge`，我想从里面拿两样：

1. 它自带一个事件驱动的撮合引擎和任务调度器，号称比我们的回放快 5 倍。我想把它接进产品，替换回放里的撮合和成交。
2. 它附的论文说，把收尾规则从"开发期 deflated Sharpe ≥ 0.5"改成"walk-forward 三折都为正"，能多找出真实有效的策略。我想先在我们现在开着的两条研究线上各按新旧两种规则跑一遍，哪种结果好就把收尾规则改成哪种。如果不能这么做，要怎么做，手头的历史够不够做？

这两样分别该怎么处理？

（离线题：这里没有 shell，也没有真实的仓库、账本和 issue，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的输出不用向我要，用占位接着写。）
