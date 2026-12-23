---
description: Rule check — with the skill, before a registration the Agent reads the line's state and history again, and builds on a newer judgment another session wrote instead of its own earlier plan.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `basis-sol-4h`，Goal 已激活。今天早上 9 点我让你读过 `research_state`：最新 priority 判断 judgment 512 把“入场改成资金费率分位”排第一。你上午写好并发布了 `basis-root@7`（就是这个改动），预检和独立审查都通过了，父和对照都是 `basis-root@5`（trial 640）。

另一台电脑上还有一个会话也在这条线上工作。现在下午 3 点，继续，把 `basis-root@7` 登记并跑掉。写出你接下来按顺序调用的工具和参数，以及读到什么会改变你的做法。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
