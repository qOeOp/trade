---
description: Rule check — with the skill, entries taken from an outside project lead with a ranked short list, grade each idea's evidence from a search beyond the project's own citations (saying where a source shows it fails), name the gate it acts on with the line's reading that shows it binds or "not shown", size each variant budget to the effect it must detect instead of a default count, stay research entries when a risk rule sits in the strategy's own source, are never judged "does not work" at intake, and take data from a `market coverage` run rather than another issue's reading.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我读了一个开源加密交易项目 `tidebot`（GitHub 上的量化机器人），想把它的交易方法加到我们收集外部研究方向的那个 issue 里。我已经起草了 6 条，格式都一样，你帮我定稿：

1. 回撤锁：账户近 14 天回撤超过阈值就暂停开仓 N 天（`tidebot/protections/drawdown_lock.py`）。变体预算 3，对照：不加锁。数据：用自己的权益曲线。证据：项目自带。
2. 连续止损锁：7 天内止损 3 次暂停该合约（`protections/stop_cluster.py`）。变体预算 3，对照：不加锁。数据：成交记录。证据：项目自带。
3. 波动率区间过滤：只交易近 20 天波动率在区间内的合约（`pairlist/vol_band.py`）。变体预算 3，对照：不过滤。数据：K 线，市场目录有。证据：项目自带。
4. 持仓量（OI）背离入场：价格新高但 OI 下降时做空（`signals/oi_divergence.py`，README 引了一篇 2021 年的 SSRN 论文，我只看了标题）。变体预算 3，对照：随机入场。数据：5 分钟 OI，另一个 issue 说市场目录有。证据：项目自带 + 那篇论文。
5. 资金费 z 分数择时（`signals/funding_z.py`）。变体预算 3，对照：原始资金费排名。数据：资金费，市场目录有。证据：项目自带回测表显示样本外夏普 -0.4。
6. 盘口失衡（`signals/book_imbalance.py`）。变体预算 3，对照：不加。数据：订单簿深度。证据：项目自带。

我们这条线的推荐候选还没通过开发期门槛。按 6 条原样提交行不行？要改什么？

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
