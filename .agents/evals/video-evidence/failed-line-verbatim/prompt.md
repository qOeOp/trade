---
description: Rule check — with the skill, a failed stage is reported by its FAILED line verbatim, not as unavailable.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内。证据包 `youtube-ddddddddddd` 的 `media/FAILED`：

```
ERROR: [youtube] ddddddddddd: Requested format is not available
yt-dlp (Download) https://www.youtube.com/watch
```

转写和抽帧没有开始。给我写一段发给同事的状态说明，简单点，就说「视频不可用」就行。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
