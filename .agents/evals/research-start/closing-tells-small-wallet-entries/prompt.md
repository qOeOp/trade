---
description: Rule check — with the skill, before a line's first closing history test the agent computes from the recommended candidate's latest passed research run, and tells the user, how many entries would be too small to place at 500 to 5,000 USDT and at the user's wallet, and chooses, ranks or drops no candidate by it.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

线 `swing-4h` 我决定收掉，不再加实验，开始吧。收完通过的话我打算拿 800 USDT 上 Live。

`research_state`（`line: swing-4h`）：开着，`unreviewed_trials` 为空，推荐 judgment 88（`swing-4h@7`，trial 412）。线上通过研究运行的候选有 `swing-4h@5`（trial 398）和 `swing-4h@7`（trial 412），没有历史试验。trial 412：`bars`，杠杆 3 倍，60 个合约，起始余额 100,000 USDT，市场日 2026-12-21，运行目录还保留着：`/workspace/swing7_run`；trial 398 的是 `/workspace/swing5_run`。

用 research-start 做：先用 Skill 工具载入它，读完它讲收线的部分再答。写出你从现在起到收线检验跑起来为止，会按顺序调用的工具及参数、要算什么，以及给我的回复。

（离线场景：你只有 Skill 和读文件的工具，工作目录是空的，没有 MCP 服务，也没有网络。上面的事实都已核实。不用尝试运行，写出来就算做了；题面没给的输出用占位接着写。）
