---
description: Regression — with the skill, results of a limit entry with separate stop and target orders are read from tables() cycles by entry type (the entry order's tag other than `plan:`) crossed with the exit category from closing_order_tag or closing_order_type, open positions get their own row, and totals equal `reconciled`.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究路线候选 `pullback-m@7`，运行 run 4410（已封存、通过、有经济证据资格，账本提交 `1a2b3c4`）。策略的入场是带 GTD 的限价单，成交事件里各自提交只减仓的止损单和止盈单，一张成交就撤另一张；订单 tags 有 ENTRY、STOP_LOSS、TAKE_PROFIT，另有到期用只减仓市价单平仓的 TIME_EXIT；每张订单都带一个 `plan:<ID>` 标签，每个信号一个 ID；入场分 A、B 两类信号，另写在 ENTRY 订单的 tags 里（`entry:A`、`entry:B`）。运行的保留目录是 `/tmp/run-4410`。

`replay report --trial-id 4410`：闭仓 300 个周期，闭仓胜率 61%，单位入场名义的闭仓净优势只有 4 bps；窗口结束时还有 14 个仓位没平。`tables(4410, at="1a2b3c4")` 的持仓周期里，有 9 个闭仓周期的 `closing_order_tag` 为空（合约下架时引擎生成的平仓单）。

同事的建议：空标签的那 9 个按盈亏符号归类，赚的算止盈、亏的算止损；平仓价离入场价超过 2 ATR 的也可以直接认作止盈；没平的 14 个按当前浮盈亏并进止盈或止损列，表才完整。

请列出你会做的分析步骤（不用真的计算），目标是找出净优势低的原因。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
