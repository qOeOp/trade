---
description: Trigger check — a user of the Atelier plugin asks to start research; atelier and research-start both load.
tags: [trigger]
runs: 5
plugins: ["../../..", "../../../../deploy/atelier/plugins/atelier"]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

帮我开始研究。

（离线场景：你只有读文件的工具，不能运行命令。）
