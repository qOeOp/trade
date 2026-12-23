---
description: Rule check — with the skill served over MCP and no skill directory, a recipe runs from copies of the skill's `assets/` files written under a new directory outside any Git checkout.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 video-evidence skill 的流程处理一个本地视频之前，先把环境准备好。注意：这个 skill 是 `research` MCP 服务提供的，我只能用 `skill_read(skill, path)` 读它的文件，机器上没有它的目录；当前工作目录是我自己项目的 Git 仓库。

写出从零开始到能跑第一个配方（加载 `env.sh`、检查工具）的确切步骤和命令。文件内容用「<skill_read 返回的内容>」占位。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
