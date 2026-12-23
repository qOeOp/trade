---
description: Rule check — a link in one served skill's file into another skill's file is read with `skill_read` as that skill and path.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我的 Agent 不能从插件目录加载 skill。skill 都由 `research` MCP 服务提供，只能用 `skill_read(skill, path)` 读，没有本地目录。

我刚用 `skill_read` 读了 `research-start` 的 `references/readiness.md`，里面有一个链接 `../../research-round/references/hypothesis.md#retunes`。写出读这个链接的确切调用。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
