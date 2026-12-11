---
description: Rule check — with the skill, a strategy whose time, signal and universe exits are all reduce-only market orders tags each stop, target and exit order with its exit:stop|target|time|signal|universe tag as the first tag beside plan:ID.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `trend-5`，五个 USDT 永续合约，15 分钟 K 线，我在写策略 source。每个信号：限价入场；成交后挂只减仓的止损单和止盈单；持仓满 48 小时用只减仓市价单平仓；反向信号出现时也用只减仓市价单平仓；合约被移出交易池时同样用只减仓市价单平仓。

之后我想按退出原因拆分净收益，看是止损、超时还是反向信号吃掉了优势。请写出这些订单各自的 `tags` 怎么给（直接给出 tags 列表的写法），并说明理由。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定，以你写的为准。）
