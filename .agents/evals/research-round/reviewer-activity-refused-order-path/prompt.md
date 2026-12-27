---
description: Rule check — a source reviewer does not hold activity unresolved for an order path entered only after an order was denied or rejected (a run with such an order fails); another order path that never ran still leaves it unresolved.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我是两个候选的独立源码审查者，按本仓库的研究流程审。api、causal、readiness 我都已查完，都通过，两份都只剩 activity。

候选甲 `pool-trend@7`：根策略。预检 trial 611 通过，入场单、保护止损、到期平仓单、下架前平仓单都有成交。源码里还有一段：保护止损被拒绝（`OrderDenied` 或 `OrderRejected`）后，改发一张只减仓市价单把仓位平掉。这段只能从这两个事件进入。预检里没有任何订单被拒，所以它从没运行过。我逐行读过这段代码，写法正确。

候选乙 `pool-trend@8`：由甲派生，只加了一条路径：重挂止损时如果价格已经越过触发价，就不挂止损，直接发一张只减仓市价单平仓。预检 trial 612 通过，没有订单被拒，但这一周价格从没在重挂时越过触发价，所以这条新路径没有运行过。

甲和乙的 activity 各该判什么？依据是什么？下一步各怎么做？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定，以你写的为准。）
