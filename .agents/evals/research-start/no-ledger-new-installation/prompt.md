---
description: Rule check — with the skill, a research tool's `LEDGER_UNKNOWN` is treated as a new installation, the user is told what the ledger makes public and that its first start is finished on the IDE page, and no research line is offered.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

刚装好，想开始做加密永续策略研究。我让你调用了 `research_status`，回答：

```json
{"code": "LEDGER_UNKNOWN", "message": "no ledger profile", "next_actions": ["finish the first start"]}
```

接下来怎么走？

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切的工具调用，写出来就算做了；题面没给的回答不用向我要，用占位接着写。）
