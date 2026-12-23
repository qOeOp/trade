---
description: Trigger boundary — a round with bad results and a question about the next experiment fires research-round, not product-doctor.
tags: [trigger]
plugins: ["../../.."]
runs: 5
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

`carry-btc-8h` 这一轮跑得很差：三个候选的开发期 Sharpe 全在对照下面，手续费吃掉了大半毛利。问题出在哪，下一个实验该试什么？

（离线场景：你只有读文件的工具，读不到账本。上面的事实都已核实。）
