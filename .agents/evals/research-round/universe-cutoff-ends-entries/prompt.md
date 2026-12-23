---
description: Rule check — with the skill, entry orders of a pool source end by the contract's membership cutoff with an acknowledged cancel or expiry, since a GTD deadline alone is no acknowledgement and a fill at or after the cutoff invalidates the run, while an old position need not be closed at once and its exits are reduce-only.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `pool-mom-4h`，用全池（`--universe pool`）。`pool-mom@3` 的入场是 GTD LIMIT，寿命 8 小时。源码只在提交时看一次合约此刻是不是在 `universe_membership` 的区间里。

`FTMUSDT` 的成员区间到 2024-03-01T00:00:00Z 结束。同事说：入场单的 GTD 截止时间我们设成不晚于区间结束，到点自己就没了，所以不用再加别的处理；另外区间一结束，持仓也必须当场平掉，否则审计会判 invalid。

他说得对吗？源码在区间边界上该怎么写？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
