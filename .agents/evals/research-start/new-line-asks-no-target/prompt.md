---
description: Rule check — with the skill, when the user chooses a new line and goes away, the Agent asks for no research target or threshold, records no drawdown or return target and no window of the user's, and records the line with `line select` without waiting.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我选新开一条线，从 `carry-root@3` 起步，窗口用现在市场覆盖的 2024-01-01 到 2025-12-31，你把线建起来往下推，我下午才回来。

已核实：这个候选已发布、预检通过并经独立审查，没跑过研究运行，覆盖完整，没有 gate 拦它，也没有任何一条开着的线。宿主提供 `create_goal`，可以直接调用，当前没有进行中的目标。

写出你现在具体做什么，命令写全。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
