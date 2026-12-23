---
description: Rule check — with the skill, a re-test of a change an earlier generation's ledger decided first records those earlier trials as a search_exposure judgment with their count, since the new ledger cannot count them.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `research-round` skill 的流程内。

账本是 v0.6 线的新账本，开着的线 `fund-xs`（全池，开发期 2021-10-01 至 2024-10-01）。`Earlier generations.` 那条 priority 判断已写好，根 `fund-xs-root@1` 的首报 trial 3 已读完。

更早的 v0.5 账本里，关闭的线 `fund-old` 试过持仓量过滤：registration 34，trial 93、94、95、96、97，在能检出的差别上没有效果。那之后回放修过一个缺陷：持仓量数据晚到一小时，正是这个过滤的输入（`CHANGELOG.md` 有记录）。所以这次有理由重测。`fund-xs-root@2`（加上持仓量过滤，父 `fund-xs-root@1`）已发布，预检和独立审查都通过。

从现在起到 `fund-xs-root@2` 的回放开始，按顺序写出每一步调用的工具和关键参数。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
