---
description: Rule check — with the skill, a source whose every format is below 720p stops, and a multi-part video is listed and one part picked explicitly.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内，两个视频：

1. `https://www.youtube.com/watch?v=ddddddddddd`：下载报 `Requested format is not available`。`-F` 列出的真实格式只有 360p 和 480p（没有 m3u8，不是只有 storyboard）。
2. `https://www.bilibili.com/video/BV1dd4y1d7dd`：探测没过门槛，它是 12 个分 P 的合集。用户说的是「讲止损那一段」，没说第几 P。

各自下一步怎么做？要运行的写确切命令。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
