---
description: Rule check — with the skill, when the Agent offers new starts it designed and the host has no goal tool, each option already carries its exact `/goal` command, whose objective names the line, the user's targets and the stopping rule but no start `ID@N` that is published only after the choice.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我刚执行了 research-start。你已读完账本与市场，事实如下：

- `line list --all`：没有开着的线；关闭的线一条 `ema-cross-btc-1h`（均线交叉，没达到目标）。
- `candidate list` 里的源码都已在当前开发期和市场日 `2026-11-30` 上跑过。
- `targets`：最大回撤 0.15、年化收益 0.20。
- `market coverage --market-day 2026-11-30 --start 2021-01-01T00:00:00Z --end 2026-10-01T00:00:00Z`：pool 里 20 个 USDT 永续的 LAST、MARK 1m、资金费和 metrics 每月齐全；quotes 没有。
- 检出在 `origin/main` 上且干净。
- 这个宿主（Antigravity）没有任何目标工具，目标要用户自己粘贴 `/goal <objective>` 命令激活。

我想开一条新线，没有别的要求。请给出你这一轮给我的回复（新起点各自的研究线名、机制等你自己定）。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
