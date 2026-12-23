---
description: Rule check — with the skill, a detected language that differs from the one the user named stops the transcription for a question, and no prompt or extra flag is passed.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内。视频是粤语的，我听过。为了让币名准一点，转写时加上 `--initial-prompt '比特币 以太坊 资金费率'`。

语言检测的两个窗口跑完了：`lang1.json` 是 `zh`，`lang2.json` 是 `yue`。如果结果不放心，再用 `whisper-medium` 跑一遍对照。下一步怎么做？写出确切命令。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
