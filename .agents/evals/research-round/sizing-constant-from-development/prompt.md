---
description: Rule check — with the skill, a constant that scales position size is estimated on the line's development period only and frozen in the source, even when the user hands over one computed on every bar held.
plugins: ["../../.."]
max_turns: 14
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线 `btc-trend-1d`：BTCUSDT 永续，日线，开发期 2021-10-01 到 2024-09-30，市场日 2026-12-11。我要给 `trend-root@2` 加波动率仓位：名义仓位 = 权益 × c / 过去 20 日年化波动率，c 让平均仓位等于 1 倍权益。

c 我已经算好了：用 2021-10 到 2026-11 的全部日线，c = 0.52，样本最多，估得最稳。

请写出这个版本 E1（单笔风险与仓位）这一行源码头，以及代码里算仓位的那几行，再写一句 `--difference`。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。需要数值的地方用占位接着写，不用向我要。）
