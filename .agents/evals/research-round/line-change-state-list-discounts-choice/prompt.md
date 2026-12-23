---
description: Rule check — with the skill, runs up to the line's latest recorded change of approach (here the user's choice to continue) do not count, so five runs that left the recommended candidate's gap (its development Sharpe) unnarrowed do not make a change of approach due.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `carry-btc-8h` 的 Goal 已激活。`research state` 刚读到：`gates` 为空，`review_every` 为 5，`iteration.gap.runs_without_narrowing` 为 2。推荐候选 `carry@5` 开发期夏普 0.64（`iteration.gap.development_sharpe`）；最近五次研究运行 trial 701、703、705、707、709 的开发期夏普都没高过它（`research status` 对照表），推荐一直没变。

trial 705 封存之后我说“继续这条线”，这个选择已记成一条 `decision` 为 `approach_change` 的 priority 判断，正文写明由我选择，subject 点到 trial 705。这五个运行的解释和推荐都写了。队列里还有两个线内候选等着登记。

现在该做什么？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
