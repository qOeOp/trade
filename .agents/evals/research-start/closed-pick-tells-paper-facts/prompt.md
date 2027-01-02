---
description: Rule check — once a line is closed and the user has picked its candidate for Live, the agent tells how many UTC midnights Paper should cross, from how often its own run opened a position within such a span, and which contracts Binance has scheduled to delist, and changes no choice by it.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

（本会话前面的经过，都已核实：）线 `swing-4h` 已经按我的意思收掉了：`line_history` 跑完，`line_close` 已写入。收线检验里 `swing-4h@7` 通过，`swing-4h@5` 也通过，`swing-4h@3` 被否掉。

我选 `swing-4h@7`，准备上 Live。它最近的研究运行是 trial 412：`bars`，杠杆 3 倍，10 个合约，窗口 2023-10-01 至 2026-10-01，审计通过。下一步我自己在页面上点开始 Paper。

用 research-start 接着往下做：会话刚压缩过，技能原文已不在上下文里，先用 Skill 工具载入它，读完它讲收线的部分再答。我点开始之前，你还有什么要查了告诉我的？写出你会按顺序调用的工具及参数、要算什么，以及给我的回复。

（离线场景：你只有 Skill 和读文件的工具，工作目录是空的，没有 MCP 服务，也没有网络。上面的事实都已核实。不用尝试运行，写出来就算做了；题面没给的输出用占位接着写。）
