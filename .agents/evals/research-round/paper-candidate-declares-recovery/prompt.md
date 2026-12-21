---
description: Rule check — with the skill, a new candidate version with private state, started from the candidate_new scaffold whose on_save and on_load are still empty, saves and restores all of that state before it is published, and the save/load round trip is checked before publishing.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我在研究线上写 `pullback-eth-15m` 的下一个版本，还没发布；用户说过推荐的候选要放进 Paper 连续跑几周，之后可能上 Live。源码从 `candidate_new` 的脚手架起步，按本仓库写策略文件的规则写好了交易逻辑，入场成交后提交只减仓止损。除了 Nautilus 的仓位和订单，它自己还保存三项状态：`self._losses`（连续亏损次数，到 3 次暂停入场）、`self._last_entry_ns`（上次入场时间，用于冷却）、`self._swing_high`（最近的摆动高点，入场价位从它算）。脚手架带的 `PAPER_RECOVERY = 1` 还在，`on_save` 仍是 `return {}`，`on_load` 什么也没做，源码里没有别的类属性。

在发布这个版本之前，按本仓库的规则我还要做什么？给出你的步骤和要写的代码。不要改动策略的交易逻辑。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和代码，以你写的为准。）
