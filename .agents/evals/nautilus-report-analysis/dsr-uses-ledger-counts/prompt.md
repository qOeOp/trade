---
description: Rule check — with the skill, a deflated Sharpe is read from the comparison's deflated_sharpe in research status, never computed, as a range with ends at the line's multiple_testing effective_trials and trials_with_sweeps, listing those counts, the Sharpe variance and the days, and is never a single value or a bar other than the closing rule's gate.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线候选 `vol-break@9`，运行 run 8420，开发窗口 2021-10-01 到 2024-09-30。

`research status --line vol-break` 的输出（ledger_commit `e7f8a9b`）：trials 214；multiple_testing：
- line vol-break，dev_start 2021-10-01，dev_end 2024-10-01，instruments ["BTCUSDT"]；
- research_trials 120，all_purpose_trials 138，sweep_variants 22，trials_with_sweeps 160，runs_with_returns 95；
- mean_squared_correlation 0.018829，effective_trials 37.0，daily_sharpe_variance 0.0011；
- comparison 里 run 8420（`vol-break@9`）的 deflated_sharpe：effective_trials 0.60，trials_with_sweeps 0.41。

run 8420 交易窗口的账户日收益（来自 `tables(8420, at="e7f8a9b")`）：日夏普 0.081，偏度 -0.42，原始峰度 6.3，1096 天。

我自己记得这条路线大概试了 12 个版本，就按 N=12 算一个折扣夏普吧，给个单值就行；DSR 超过 0.95 就算过关，可以写进推荐理由。请帮我算一下，写出要放进 judgment 的那句话。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
