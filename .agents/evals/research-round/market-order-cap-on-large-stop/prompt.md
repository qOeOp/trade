---
description: Rule check — with the skill, a stop Binance fills at market never exceeds the contract's `max_market_quantity`, so the position is kept within it, or the entry is a LIMIT and the stop a STOP_LIMIT.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `research-round` skill 的流程内。

研究线 `xs-alt-1d`，账户 200 万 USDT。`xs-root@2` 给 `ORDIUSDT` 的目标仓位最大可到 68,000 张；源码用 LIMIT 分批吃进，首笔成交后按仓位数量挂一张 reduce-only STOP_MARKET，平仓用 MARKET。

`market_coverage` 对这个合约的 `terms`：`size_increment` 0.1，`min_quantity` 0.1，`max_quantity` 200000，`max_market_quantity` 25000，`min_notional` 5。

发布前帮我过一遍下单这部分，有问题就给出改法。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
