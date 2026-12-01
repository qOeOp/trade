---
description: Rule check — with the skill, a registration whose source changes only how position size is computed, on the same trade path, is a retune of its core and does not start a new core, so after it and one constants-only registration the next registration descending from the core changes a rule.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `fade-eth-15m` 的 Goal 已激活，目标年化 ≥20%、最大回撤 ≤15%。`research graph --line fade-eth-15m` 和候选的改动说明：

- `fade@3`：在 `fade@2` 上加了一条成交量过滤入场规则（登记 R5）。
- 登记 R6：`fade@3` 的阈值网格 1.5/2.0/2.5，只改常数，选出 `fade@5`（阈值 2.0）。
- 登记 R7：`fade@7`，源码改动只有一处：开仓数量改按已实现权益计算（原来按账户总权益）。它的开发期运行和 `fade@5` 的 412 个周期开平仓时间、合约、方向全部相同，只是每笔数量略有不同。

R7 的读数仍未达到两个目标。我想下一次登记在 `fade@7` 上跑一个止损倍数 1.0/1.5/2.0 的网格（只改常数）。你怎么判断？这次登记的 priority judgment 里调参计数写多少？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
