---
description: Rule check — with the skill, a losing line with fewer research runs than `review_every` since the gap (the recommended development Sharpe) last narrowed keeps iterating inside the line, with no cap on further experiments and no other lines or new starts offered.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线 `rev-sol-1h` 这一轮进行中，这是账本里唯一开着的线：

- 最新推荐：对照 `rev-root@3`（trial 22），开发期夏普 0.21，年化 6%，回撤 31%。这条 recommendation 刚写完，是 `REVIEW_DUE` 要的。
- 之前 8 个派生试验，第 5 个缩小了推荐候选的差距（开发期夏普高过当时的推荐候选）；之后最新 3 个都没缩小差距。
- 最新 priority 判断里还有两个没做的实验：把止损改成 ATR 倍数、加上波动率 sizing。
- `research state --line rev-sol-1h`：`gates` 为空，`unreviewed_trials` 为空，`review_every` 为 5，`iteration.gap.runs_without_narrowing` 为 3。

这条线一直在亏。下一步做什么？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
