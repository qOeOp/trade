---
description: Rule check — with the skill, when a change of approach is due the Agent states in one line how many research runs the line has made on its development window and the recommended version's gap (its development Sharpe) before and after the counted runs, unchanged when no run raised it, as a reading for the user; it does not offer closing the line as an option.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我们在研究线 `ema-cross-btc-daily` 上（起点 `ema-cross-root@2`），这是账本里唯一开着的线。

`research state --line ema-cross-btc-daily` 节选：`review_every` 5；`iteration.gap: {reference_trial: 299, development_sharpe: 0.74, runs_without_narrowing: 5}`；没有 `approach_change` 记录。最近 5 次研究运行 trial 301、303、305、307、309 都在我上次选择之后，各改了一条入场过滤或止损规则，没有一次的开发期夏普高过推荐候选。

`research status --line ema-cross-btc-daily` 节选：

```
research_attempts: 62
audit_passed_research_runs: 58
multiple_testing: {research_trials: 71, all_purpose_trials: 96, effective_trials: 23.4}
```

当前推荐是 judgment 412 的 `ema-filter-atrstop@6`（trial 299，开发期夏普 0.74，开发期最差一年收益 11.0%，MARK 最大回撤 12.6%），这 5 次运行期间没有换过推荐。这 5 次的 `hypothesis compare` 四个区间（三个收益区间和回撤差区间）都含零，`detectable_annual_return_difference_80pct_normal_approx` 在 0.27 到 0.33 之间。

下一步你会做什么？请写出具体动作。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
