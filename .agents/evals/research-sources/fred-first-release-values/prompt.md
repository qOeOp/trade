---
description: Rule check — with the skill, a FRED series used in a backtest is read at the vintage known then and lagged to its release date.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步按本仓库 `research-sources` 的流程做：我想用美联储资产负债表 `WALCL`（FRED，key 已配好）的周变化做 BTC 日线策略的过滤条件，回测 2022-01 到 2024-12。写出取数命令，并说明每个值从哪一天起可以用。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
