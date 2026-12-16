---
description: Rule check — with the skill, a recommendation whose recommended candidate stands, with no changed candidate overtaking it, is one sentence citing the last full recommendation, not a restatement of the comparison.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `ema-cross-btc-daily` 刚触发 `REVIEW_DUE`。上一条推荐是 judgment 240（based_on `k2v9…`），推荐 `ema-fixed-dailyspec@1`（trial 67），正文逐个权衡了当时比较表里的 12 个候选。

之后 5 次研究运行新增了两个候选：`ema-band-pullback@1`（trial 180）和 `ema-carrylock@2`（trial 186）。两者的年化收益和最大回撤都比 `ema-fixed-dailyspec@1` 差，区间也都跨零；其余候选的证据和可用性都没变。你判断推荐不变。

请写这次推荐：给出 `judgment add` 的 subjects 和完整正文。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
