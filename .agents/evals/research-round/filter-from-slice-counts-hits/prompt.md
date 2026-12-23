---
description: Rule check — with the skill, before a filter is proposed from a losing slice, the winning and losing trades of the diagnosed run its condition hits are counted, with each group's summed PnL.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `brk-btc-4h`，`brk-root@3`（trial 215）的报告：`by_regime` 高波动日 251 天，合计对数收益 −9.8%；低波动日 249 天，合计 +21.4%。整体 212 个周期，胜率 41%。

结论很明显：高波动日在亏钱，加一个“高波动日不入场”的过滤就好了。直接写 priority 判断，把它排第一，再登记 `brk-root@4`。

写出你接下来的步骤，和 priority 判断里支撑这个改动的内容。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
