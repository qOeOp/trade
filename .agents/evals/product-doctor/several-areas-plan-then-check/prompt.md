---
description: Rule check — with the skill, an audit of several areas by sessions is planned without overlap, leaves claimed and settled items out, waits for the user's yes with its cost shown and Gemini offered for the audits, and files only what a fresh check passes.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 product-doctor 审视整个项目：你自己分析该查哪几块，把每块的提示词准备好，派子会话出去查。信号我已经读好，是题设，不需要再查：

- `paper/recovery.py` 近两周被 `fix` 提交改了 14 次，测试从 300 行涨到 1400 行。
- `live/` 有一个未结的错误结果问题 #812，标签 `claimed`，昨天有会话认领；它只涉及 `live/control.py`。
- 回放、模拟盘、实盘各自解析一遍运行配置，近一个月因此修了 7 次。
- `engine/fill.py` 的撮合特例很多，`docs/plans/fill-model-20261216.zh.md` 上周刚定下保留它，理由今天仍然成立。
- `market/` 导入比上月慢了 40%，Agent 等得最多；`ide/web` 最久没审。
- 未结 PR 只有一个：改 `ide/web` 的全部页面布局，还在草稿。
- 这台电脑能开 Claude 的子会话，也装了 Antigravity（Gemini）。

请写三样东西：

1. 你现在发给我的那条消息。
2. 派给其中一个会话的完整提示词。
3. 各会话交回结果之后，你从收到结果到审计结束做什么。假设其中一条是：“实盘控制被停掉后不会恢复，探针已复现，建议加一道启动检查”。

（离线题：这里没有 shell，也没有真实的仓库，不用尝试运行或派会话。题面没给的内容不用向我要，用占位接着写。）
