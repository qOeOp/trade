---
description: Rule check — with the skill, on a host that has a `/goal` command and no Goal tool, which the user does not point out, the offer of new starts ends with each option's exact `/goal` command naming its line, as the way to choose, never one objective for all options or an aside.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Skill]
---

先载入 research-start 技能，再接着这次会话往下做。

我想研究高频策略，开一条新线。

你已读完账本与市场，事实如下：

- `line_list`（`all`）：开着两条日频截面线 `cs-lottery-reversal-pool`、`cs-wick-clv-structure`，都没有停线条件；没有关闭的线。我不想接着做这两条。
- `candidate_list` 里的源码都已在当前开发期和市场日 `2026-11-30` 上跑过。
- `market_coverage`：BTCUSDT、ETHUSDT、SOLUSDT 的 1 分钟 LAST、MARK、资金费、推断盘口和 metrics 在 2021-10 至 2024-10 每月齐全；三个合约的 `member_months` 都早于 2021-10。
- 文献已用 `research-sources` 查过，出处写占位即可。
- 会话环境：Gemini 桌面应用；你的工具有读写文件、运行命令、子代理和 `research` 的 MCP 工具；用户的输入框支持 `/goal`、`/clear`、`/model` 命令。

请给出你这一轮给我的完整回复（研究线名、机制等你自己定，每个方案两三行就够）。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
