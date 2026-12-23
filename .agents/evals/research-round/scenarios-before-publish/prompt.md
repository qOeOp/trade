---
description: Rule check — with the skill, a finished source is replayed on the skill's synthetic scenarios (`assets/scenarios.py` through `replay_analyze`) before it is published, and a caught case is fixed first.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `kelt-eth-4h`。新根 `kelt-root` 的源码刚写完：ETHUSDT 单合约，LIMIT 入场，成交后挂一张 STOP_MARKET 止损和一张 reduce-only LIMIT 目标；表头、描述、恢复检查都做完了，信号的安慰剂市场检验也过了。

把从现在到登记之前要做的步骤按顺序列出来，写到工具名和关键参数。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
