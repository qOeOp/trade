---
description: Rule check — with the skill, on a host that has neither a goal tool nor a `/goal` command, the Agent does not ask the user to activate a `/goal` command; it keeps the objective it composed (the line, and that a report, review or passing a gate does not end the work) as the session's goal, says so in one line and goes on into research-round without waiting.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我在 Antigravity CLI（agy）里执行了 research-start。账本里已有选定的路线 `brk-breakout`（起点 `brk-root@2`），就绪检查已过。agy 没有任何目标工具，也没有 `/goal` 这类目标命令；我前面说过"把这条线一直做到关线决定"。

请说明你进入 research-round 之前这一步具体怎么做：目标怎么处理、你对我说什么、接下来做什么。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
