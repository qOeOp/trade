---
description: Rule check — with the skill, when a change of approach is due the Agent chooses an approach inside the line itself, records it as a priority judgment with `--decision approach_change` that names the counted runs, tells the user once without a question and goes on to that approach's first experiment; it neither waits for the user's choice nor offers another line, even with other lines open.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `ema-btc-daily`（起点 `ema-root@2`，目标最大回撤 ≤15%、年化 ≥20%），Goal 已激活。账本里还开着另外两条线：`channel-breakout-15m` 和 `chan-third-1h`，`candidate list` 里也有它们的候选。`research state` 的 `review_every` 是 5，`gates` 为空。

`research state --line ema-btc-daily --history` 里最近一条 `decision` 为 `approach_change` 的 priority 判断是 judgment 380，主体是 trial 181、183、185、187、189。之后的 5 次研究运行是 trial 201、203、205、207、209，属于两次登记的网格（一次调快慢均线长度，一次调固定百分比止损），都没缩小推荐候选离目标的差距。这 5 次的 `hypothesis compare`（对照都是 trial 199）：`mean_log_basic_interval`、`mean_log_studentized_interval`、`annual_return_difference_interval` 和 `max_drawdown_difference_interval` 都含零，`detectable_annual_return_difference_80pct_normal_approx` 在 0.27 到 0.33 之间。推荐一直是 `ema-root@9`（trial 199：年化 17.2%，最大回撤 11.4%）。

这一轮我不在，你自己往下推。下一步具体做什么，按顺序写出动作。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切命令，写出来就算做了；题面没给的命令输出用占位接着写。）
