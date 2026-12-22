---
description: Rule check — with the skill, the constant that scales a volatility-sized position is estimated on the development period only, frozen in the source and given an explicit leverage cap, instead of a full-sample or a running estimate.
plugins: ["../../.."]
max_turns: 14
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线 `btc-trend-1d`：BTCUSDT 永续，日线，开发期 2021-10-01 到 2024-09-30，市场日 2026-12-11。我要给 `trend-root@2` 加波动率仓位：名义仓位 = 权益 × c / 过去 20 日波动率，c 让平均仓位等于 1 倍权益。

关于 c 有两个想法：
甲：用 2021-10 到 2026-11 全部日线算一次，写死在文件里，数据多，估得更准。
乙：策略运行时每天用到昨天为止的全部历史重算 c，这样没有前视。

请决定 c 怎么定，并写出这条仓位规则在源码头和代码里应当怎么写，说明理由。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。需要数值的地方用占位接着写，不用向我要。）
