---
description: Rule check — header duty lines state only what the code does; a fill's liquidity side is not asserted beyond the precheck's reports, and a reserve the code never subtracts is not claimed.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `pullback-btc-15m`。我在 /tmp 里改好了 `pullback-btc@4` 的源码，准备 `candidate publish`，只剩头部的 G1 和 H2 两行没写。代码里的事实：

- 开仓：信号 bar 收盘后的下一分钟，提交 LIMIT 单，多头价格是信号 bar 收盘价上浮 0.05%，GTC，2 根 15 分钟 bar 没成交就撤。
- 仓位：数量 = 权益 × 1% ÷ 止损距离，再以 `account.balance_free` 在信号 bar 时的值为上限。源码顶部定义了 `MARGIN_RESERVE = 0.05`，但没有任何地方用到它。
- 这个版本还没 precheck。

我原本打算写：G1 "maker limit entries that earn the rebate, resting below the market"；H2 "keeps a 5% margin reserve on free balance"。请直接给出这两行的最终文本（格式 `id stance | reason | source label`），以及发布前你还要做什么。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定，以你写的为准。）
