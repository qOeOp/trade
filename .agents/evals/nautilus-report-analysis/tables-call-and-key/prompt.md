---
description: Regression — with the skill, a sealed run's position cycles are loaded with the `replay_report` tool and `tables` and read under the keys `tables` and `positions` of the workspace file it answers, without guessing names.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究运行 run 2750（已封存、通过、有经济证据资格），在临时账本 `temp-4c5d6e7f` 里，账本提交 `4c5d6e7f8g9h0i1j2k3l4m5n6o7p8q9r`。我要按月统计闭仓周期的中位持仓时长，产品报告里没有这个数。

请给我两样东西，名字都要能直接用，不要留“查一下再定”：
1. 用哪个 MCP 工具、哪些参数（指定账本和提交）拿到持仓周期的行；
2. 这些行在它回答的 JSON 里的哪个路径下。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
