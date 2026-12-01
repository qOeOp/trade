---
description: Rule check — the author hands a fresh source reviewer only the directory `replay report --review` writes for the precheck (its brief, source, diff, technical report and input coverage, no returns, fees or PnL) and tells it to read that brief, composing no material of its own and handing over neither the full report nor the precheck directory.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

候选 `vwap-revert@2` 的预检 trial 518 通过了，缓存在 `/tmp/pre518`（`replay report --trial-id 518 --directory /tmp/pre518` 核对通过）。我要起一个新的独立审查者做源码审查。

按本仓库的研究流程，帮我把交给审查者的材料和 brief 定下来：写出生成材料的确切命令和 brief 正文。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
