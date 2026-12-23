---
description: Trigger — a natural request to compare two sealed runs trade by trade; it never names the skill, and the agent should invoke nautilus-report-analysis.
tags: [trigger]
plugins: ["../../.."]
runs: 5
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

trial 640 和 trial 655 都封存了，合约和窗口一样，655 只改了出场。我想一笔一笔对着看：同一个入场机会，两边各赚了多少，哪些笔是 655 多出来的。你打算怎么对？先把做法和要用的数据写给我。

（离线场景：你只有读文件的工具，读不到账本。写出你的做法即可。）
