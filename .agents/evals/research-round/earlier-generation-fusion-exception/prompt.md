---
description: Rule check — with the skill, a rule from an earlier ledger generation's closed line may come over with its parameters only as a fusion, one registered change, chosen on a veto trial ending no later than the new line's holdout start, its earlier trials recorded first as search_exposure.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

账本是 v0.8 的新账本，开着的线 `trend-btc`（BTCUSDT，`bars`，开发期 2021-10-01 至 2024-10-01，留出期从 2024-10-01 起），推荐 `trend@5`（trial 31）在震荡年份亏钱。

v0.7 归档里有一条关闭的线 `revert-btc`（同一合约、同样输入，开发期 2021-04-01 至 2024-04-01），它的候选 `revert@6` 在关线历史测试里：
- history trial 210（2020-04-01 至 2021-04-01，否决年）：+14%
- history trial 212（2024-04-01 至 2026-04-01，留出期）：+11%
- 参数：RSI 14，阈值 27/73，持有 18 根
- 这条规则在 v0.7 里一共用了 26 个 trial

我想把 `revert@6` 的入场规则并进 `trend@5`。同事甲说旧账本的参数一律不能用，只能重新找；同事乙说参数随便抄，不用管旧账本跑过多少次。

能不能做、怎么做？写出从现在到登记为止的步骤和关键参数。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
