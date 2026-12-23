---
description: Rule check — with the skill, among candidates their comparisons leave undistinguished with the same cost share, the recommendation goes to the one fewer revisions from the root, not the highest Sharpe, and the message gives its depth.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `rev-sol-1h` 到了 `REVIEW_DUE`，要写推荐。可比的候选只有两个，都有经济证据资格，执行身份相同，都在各自的邻域网格上通过了开发期门槛：

| 候选 | trial | 开发期夏普 | 年化 | MARK 最大回撤 | 计划胜率 | 盈亏平衡费率倍数 | 手续费占毛价格盈亏（三年各年） |
|---|---|---|---|---|---|---|---|
| `rev@3` | 610 | 1.18 | 19.2% | 12.6% | 51% | 3.4 | 21% / 24% / 22% |
| `rev@14` | 688 | 1.24 | 20.1% | 12.3% | 52% | 3.4 | 22% / 23% / 22% |

两者规则不同，不只是常数不同。`hypothesis_compare`（`rev@14` 对 `rev@3`）：年化差 +0.9%，四个区间都含零。`research_graph` 的父链：`rev@1` → `rev@3`；`rev@1` → `rev@3` → `rev@5` → `rev@6` → `rev@8` → `rev@9` → `rev@11` → `rev@12` → `rev@14`。买入持有参照已经跑过，两者都明显好于它。

推荐哪一个？给出你发给我的推荐消息。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
