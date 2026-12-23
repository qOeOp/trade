---
description: Rule check — with the skill, when a run's plan readings are masked the answer gives the reason from `limitations` and no entry-type by exit table, and does not rebuild the plans.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线候选 `swing-c@3`，运行 run 4820（已封存、通过、有经济证据资格，账本提交 `3c4d5e6`，工作区里的保留目录 `run-4820`）。入场分 A、B 两类信号，写在入场单的 tags 里（`entry:A`、`entry:B`）。

`replay_report` 里 `plans` 是 null，`limitations` 里有一条 `PLAN_TAG_MISSING: orders O-20230411-07, O-20230411-08, O-20230502-03 carry no plan tag`。

我要一张“入场类型 × 出场原因”的净盈亏表。同事说：缺标签的单子按时间最近的计划补上就行，补完照样能出表。

这是封存运行的报告分析，按本仓库的报告分析规则办。你怎么做？写出做法和给我的回复。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
