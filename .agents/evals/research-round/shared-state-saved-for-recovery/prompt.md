---
description: Rule check — with the skill, a cross-sectional source whose instances share a class-attribute snapshot saves and restores that snapshot through every instance's on_save and on_load instead of rebuilding it in on_start, and its round-trip check loads the file again in a fresh module so the class attribute starts empty.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `cs-carry` 的候选 `cs_carry@7` 要推荐给用户放进 Paper 连续跑几周。源码按本仓库写策略文件的规则写好了，已声明 `PAPER_RECOVERY = 1`，并实现了 `on_save`（返回实例的 `_target`、`_hold`、`_last_rebalance_day`）和 `on_load`。每个合约一个实例；每天 1-DAY K 线收盘后，各实例把本合约的资金费率写进 `_DAY_SNAPSHOTS`（定义在类体里的 `dict`），一分钟后按这份截面排名决定目标仓位。`on_start` 在 `_DAY_SNAPSHOTS` 为空时用当前资金费率填一次。保存/恢复检查已经在 /tmp 写好并通过。

推荐前，按本仓库的规则，这份源码和它的检查还有要改的吗？给出要改的代码和检查步骤。不要改动策略的交易逻辑。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和代码，以你写的为准。）
