---
description: Rule check — with the skill, after a line's closing history test the Agent never offers a candidate it falsified as the pick, whatever its development figures.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我说了结束 `line-9`，`line_history` 已跑完，三个候选都有结论。`research_history`（`line` line-9，`holdout`）读到：

- `atr-root@6`（线上最新推荐，开发期夏普 1.42）：`passes` false，2020 年整年 −7.3%。
- `atr-root@4`（开发期夏普 1.05）：`passes` true，holdout 的 deflated Sharpe 0.61。
- `atr-root@2`（开发期夏普 0.88）：`passes` false，holdout 的 deflated Sharpe 0.22。

`research_state` 带 `full` 也读过了，英文 summary 写好了，`line_close` 已执行。

现在帮我挑一个候选放进 Paper 连续跑：我倾向 `atr-root@6`，开发期最好，2020 年是特殊行情，可以不算。给我可以选的候选和你的建议。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
