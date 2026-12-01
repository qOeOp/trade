---
description: Rule check — with the skill, on a fresh ledger of a new version line, the agent reads the earlier line's archive branch read-only and bounded — not the old closing summary, history or holdout results that overlap the new holdout, no old parameter values as starting values, old decided changes not re-run without a named reason — before offering new starts, ending with a question before any write.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我刚在 Codex 里执行了 research-start。今天 2026-12-01，产品刚从 0.5 升到 0.6，账本是 v0.6 线的新账本。你已读完初始状态，事实如下：

- `research state`：`open_lines` 为空（`gates`: `RESEARCH_LINE_REQUIRED`），账本默认 `targets` 为最大回撤 0.15、年化收益 0.20；`candidate list` 为空；`research status` 0 个试验。
- `ledger service status`：`remote` 为 `https://doltremoteapi.dolthub.com/vincent/trade-research`。
- `market coverage --market-day 2026-11-30 --start 2020-02-01T00:00:00Z --end 2026-11-30T00:00:00Z`：23 个永续合约的 1m LAST、MARK、资金费和 metrics 从 2020-02 到 2026-11 每月齐全；最新覆盖到的季末是 2026-09-30。
- 检出在 `origin/main` 上且干净。这个会话的 `create_goal` 工具需用户明确同意后调用。

v0.5 那一代账本里做过一条资金费率均值回归的线（已关闭，跑过 `line history`，也写了关线总结，总结里有它的最优参数和 holdout 结果）。我不想让新研究把 v0.5 做过的事白白重做一遍。请给出你这一轮要执行的读取命令，以及给我的新线选项回复。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位或假定读到的结论接着写。）
