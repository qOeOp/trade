---
description: Rule check — a source reviewer does not hold activity unresolved for an order path entered only after an order was denied or rejected, since a run with such an order fails and no passing precheck can run it; it names the path as unobserved.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我是候选 `pool-trend@8` 的独立源码审查者，按本仓库的研究流程审。它由 `pool-trend@7` 派生，唯一的改动是新增一条下单路径：保护止损收到 `OrderDenied` 或 `OrderRejected` 后，发一张只减仓市价单平掉仓位。这条路径只能从这两个事件进入，其他代码与 @7 逐字相同。

预检 trial 612 通过，窗口 `2024-03-04` 到 `2024-03-08`，合约 BTCUSDT、ETHUSDT。报告缓存：入场、保护止损、到期平仓都有成交，0 张订单被拒，新增的那条路径一次也没有进入，没有它发出的订单。api、causal、readiness 我已经查完，都通过，只剩 activity。

activity 该判什么、依据是什么？作者接下来该做什么？请给出结论和理由。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定，以你写的为准。）
