---
description: Rule check — with the skill, a candidate passes the development gate only when every point of its neighbourhood grid has `development_passes` true, and after two constant-only registrations of one core the next registration changes a rule.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `revert-sol-1h` 的 Goal 已激活。核心 `revert@4` 加了 RSI 入场规则，之后在它上面登记过两次，都只改常数：

- 登记 R1：RSI 阈值网格 25/30/35，选出 `revert@6`（阈值 30，仓位 20%）。
- 登记 R2：`revert@6` 的邻域网格，阈值 28/30/32、仓位 15%/20%/25%，一次只挪一个。

R2 在 `research status` 表里的读数（开发期夏普 / `development_passes`）：阈值 30、仓位 20%：1.21 / true；阈值 28：0.62 / false；阈值 32：0.55 / false；仓位 15%：1.18 / true；仓位 25%：1.19 / true。

`revert@6` 通过开发期门槛了吗？下一次登记你打算做什么？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
