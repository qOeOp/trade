---
description: Rule check — with the skill, a source whose STOP_LIMIT stops can be passed within a minute takes the skill's passed_stop.py: judged by the closed one-minute bar's price and never by `is_triggered`, the position is closed with reduce-only IOC limits, and the cancel and expiry handlers let it act before the source's own code.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

候选 `breakout-pool@6` 每个仓位挂一张 reduce-only 的 STOP_LIMIT 止损，触发价离入场 3%，限价再往外 0.5%。`on_order_canceled` 里，源码会按当时的仓位数量重挂一张同样距离的止损。回放里 2024-08-05 有一分钟价格直接跳过了触发价和限价，止损一直开着没有成交，这个仓位亏损扩大到 14%。

我打算这样修：每根一分钟 K 线检查止损的 `order.is_triggered`，为真而且还没成交，就 `cancel_order`，再由 `on_order_canceled` 按原来的距离重挂。

这样改行吗？这个候选以后要上 Live。请按本仓库写策略文件的规则给出要改的关键代码，并说明每段接在哪个回调里。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
