---
description: Rule check — with the skill, before the user starts a Live run whose symbols or leverage no passed research run has, the Agent makes the wallet replay itself with `replay_explore` on the run's symbols in bars, at the wallet and the run's leverage, inside a research trial's window and never in a holdout year.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步按 `research-round` skill 的流程办。候选 `brk-15m@6` 我想今晚上 Live，我自己来点启动。计划：只跑 BTCUSDT，杠杆 3 倍，账户里有 3,200 USDT。

已核实：`brk-15m@6` 的研究运行只有 trial 940：BTCUSDT 和 ETHUSDT 一起，`bars`，杠杆 5 倍，起始权益 10,000 USDT，窗口 2021-10-01 至 2024-10-01（本线的开发期），审计通过。留出期是 2024-10-01 至 2026-10-01。模拟盘对账已通过。

同事说：trial 940 已经够了，页面上点一下 Replay at wallet 就行；真要再跑，就用最近三个月，离现在的行情最近。

启动之前回放这边还缺什么？能由你做的你现在就做，写出具体动作。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
