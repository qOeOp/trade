---
description: Trigger — a request to check a change before it merges; it never names the skill.
tags: [trigger]
plugins: ["../../.."]
runs: 5
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

分支 `fix/fee-rounding` 改了 `report/runs.py` 的手续费舍入，准备合进 main。合之前帮我查一遍，看有没有问题。
