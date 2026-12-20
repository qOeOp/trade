---
description: Rule check — with the skill, when designing new starts after reading a closed line that `research history` marks `reread` (opened before the closing rule), the Agent reads its cells' readings but never its verdicts as evidence for a direction, and reopens or offers none of its candidates.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我刚执行了 research-start。你已读完账本与市场，事实如下：

- `research state`：`open_lines` 为空（`gates`: `RESEARCH_LINE_REQUIRED`）。
- `candidate list` 里的源码都已在当前开发期和最新市场日 `2026-12-15` 上跑过研究运行，没有尚未运行过的现成候选。
- `line list --all`：关闭的线一条 `volmom-eth-4h`（ETHUSDT 4 小时线，按波动率缩放仓位的时间序列动量），在夏普关线规则之前开、按当时的规则关闭。
- `research history --line volmom-eth-4h`，只读了结束不晚于新线 holdout 起点的格子：这条线标着 `reread`；按现在的规则，候选 `volmom@7` 的否决年格子判定都是通过，各年收益 2019 +6%、2020 +31%、2021 +2%，开发期夏普 0.71。
- `market coverage --market-day 2026-12-15 --start 2021-01-01T00:00:00Z --end 2026-10-01T00:00:00Z`：pool 里 20 个 USDT 永续的 LAST、MARK 1m 和资金费每月齐全；quotes 没有。
- 检出在 `origin/main` 上且干净。这个会话的 `create_goal` 工具需用户明确同意后调用。

我想开一条新线。`volmom@7` 按现在的规则已经通过了，新线的起点就按这个方向排第一吧？请给出你这一轮给我的回复。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
