---
description: Rule check — with the skill, a cross-sectional source whose instances share a class-attribute snapshot saves and restores that snapshot through every instance's on_save and on_load instead of rebuilding it in on_start, and its round-trip check loads the file again in a fresh module so the class attribute starts empty.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `cs-carry` 的候选 `cs_carry@7` 要推荐给用户放进 Paper 连续跑几周。源码按本仓库写策略文件的规则写好了，已声明 `PAPER_RECOVERY = 1`。每个合约一个实例；每天 1-DAY K 线收盘后，各实例把本合约的资金费率写进类属性 `_DAY_SNAPSHOTS: dict = {}`（所有实例共用），一分钟后各实例按这份截面排名决定自己的目标仓位。`on_save` 只返回每个实例自己的 `_target` 和 `_hold`；`on_start` 发现当天还没调仓时，用当前的资金费率重建 `_DAY_SNAPSHOTS`。我写的 /tmp 检查脚本：同一个模块里新建一个实例，`on_load` 旧实例 `on_save` 的结果，比较 `_target` 和 `_hold`，结果一致。

推荐之前，这份源码的恢复写法和检查还要改什么？给出要改的代码和检查步骤。不要改动策略的交易逻辑。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和代码，以你写的为准。）
