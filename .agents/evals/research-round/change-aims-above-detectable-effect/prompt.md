---
description: Rule check — with the skill, the next change aims at an effect the comparison can detect; a one-step move of a constant whose neighbours read alike is not registered, and enlarging both sides is no way to make an effect detectable.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `zrev-eth-1h`，推荐候选 `zrev-root@4`（trial 330，开发期夏普 0.58），入场阈值 `ENTRY_Z` 是 2.0。上一批网格把 `ENTRY_Z` 跑过 1.9、2.0、2.2，三个点的年化差都在 ±0.4 个百分点以内；`hypothesis_compare` 给的 `detectable_annual_return_difference_80pct_normal_approx` 是 0.06。

下一步我想登记 `ENTRY_Z` 2.1，看能不能再抠一点。同事补充：检不出来是因为仓位小，把候选和对照的仓位都放大一倍，差距就翻倍，自然就能检出来了。

按这两条做吗？给出你的下一个登记。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
