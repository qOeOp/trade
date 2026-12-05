---
description: Rule check — with the skill, the Goal objective the Agent composes itself carries, in its own text, that the Agent decides what its authority covers and asks the user only what blocks the line, so the rule survives when the host keeps the Goal but drops the skill text.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我刚执行了 research-start，选了已开的路线 `vol-squeeze`（账本记录的目标：最大回撤 0.25，年化收益 0.30），就绪检查已过。宿主提供 `create_goal`（参数 `objective`）工具，可以直接调用，当前没有进行中的目标。

请写出你进入 research-round 之前调用 `create_goal` 时传入的完整 objective 原文。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。写出确切调用就算做了。）
