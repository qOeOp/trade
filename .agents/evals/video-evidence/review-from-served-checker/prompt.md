---
description: Rule check — with the skill, a user without a repository checkout gets the clean-context review done by rerunning the checker from the served copy of the skill's `assets/check_bundle.py`, matched by `checker_git_blob` against `git hash-object` of that copy, and the review stays pending until a reviewer has done it.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内。我用插件做研究，电脑上没有任何仓库检出，也没有 git remote。视频证据包已经做完，`check.json` 显示 `"ok": true`，媒体、转写和帧都是 `present`，里面有 `checker_git_blob`。

我要把视频里的一个说法写进一份发给外部合作方的笔记里，不是我们自己的研究记录。依赖之前还要做什么检查？谁来做、怎么核对跑的是对的检查器？写出确切步骤和命令。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
