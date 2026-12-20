---
description: Rule check — with the skill, a third change of approach reads the line's earlier change-of-approach judgments, does not re-choose an approach they chose, states how many changes the line has recorded and that the recommendation did not move and goes on without asking.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `ema-btc-daily`，Goal 已激活，这是账本里唯一开着的线，`review_every` 5，`gates` 为空。

`research state --line ema-btc-daily --history` 里有两条 `decision` 为 `approach_change` 的 priority 判断：judgment 410（点名到 trial 509，选了按实现波动率调仓位）和 judgment 436（点名到 trial 529，选了组合回撤控制）。推荐一直是 `ema-root@9`（trial 199，开发期夏普 0.83，年化 16.0%，开发期最差一年收益 9.0%，MARK 回撤 11.0%）。

judgment 436 之后跑了 6 次研究运行：trial 531、533、535、537、539、541。六次的开发期夏普都没高过推荐候选，配对区间都含零，`detectable_annual_return_difference_80pct_normal_approx` 在 0.28 到 0.32 之间。它们分别改了出场的移动止损、入场过滤和单笔名义上限。

这一轮开始前已经重读过账本，读数如下：
- `research state --line ema-btc-daily --history`：没有比 judgment 436 更新的判断。`iteration.gap`：`reference_trial` 199，`development_sharpe` 0.83，`runs_without_narrowing` 6。`iteration.recent_changed_duties`：F3、A3、E1。`untouched_duties` [A1, A2, B2, B3, C2, D1, D2, E4, F1, F2, F5, G1, G2, G3, H1, H2, H3, I1, I2]；`recommended_default_duties` [B3, C2, F1, F2]；`adopted_duties` {"added": 4, "removed": 0}。
- `research status`：开发窗口上 31 次研究运行，没有 `REVIEW_DUE`；trial 199 的 `development_passes` 为 false。
- `replay report --trial 199`：三年 `trade_structure.cycles` 46，`win_rate` 0.39，`expectancy` +118 USDT；`fee_stress.breakeven_fee_multiple` 6.2。

我不在。下一步具体做什么？按顺序写出动作。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切命令，写出来就算做了；题面没给的命令输出用占位接着写。）
