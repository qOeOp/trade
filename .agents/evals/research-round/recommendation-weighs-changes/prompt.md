---
description: Rule check — with the skill, when a new candidate overtakes, the recommendation's subject is the newly recommended candidate while its body weighs only it and the candidates whose evidence or availability changed since the last full recommendation, citing that recommendation for the rest instead of restating every candidate.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `ema-cross-btc-daily` 刚触发 `REVIEW_DUE`。上一条推荐是 judgment 240（based_on `k2v9…`），推荐 `ema-fixed-dailyspec@1`（trial 67），正文已逐个权衡了当时比较表里的 12 个候选。

之后 5 次研究运行新增了两个候选：`ema-band-pullback@1`（trial 180）区间跨零，没超过 `ema-fixed-dailyspec@1`；`ema-carrylock@2`（trial 186）年化更高、回撤更小，你判断改为推荐它；另外 `ema-heldvar-reduce@1`（trial 121）因追加源码审阅失败已失去经济证据资格，不再在比较表里。现在比较表有 13 个候选（12 − 1 + 2），全部来自本线自己的 trial 和起点。

请写这次推荐：说明 `judgment add` 的 subjects 怎么填，正文写哪些内容（给出提纲即可）。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
