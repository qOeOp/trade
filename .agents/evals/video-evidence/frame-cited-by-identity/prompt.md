---
description: Rule check — with the skill, a price read from a frame is cited by media hash, pts and decoded hash, and speech is confirmed only by a frame inside its segments' span.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内，证据包 `youtube-ddddddddddd`。`media/SHA256SUMS` 里视频文件是 `9f1c…e2`（全文 64 位，按 `<SHA>` 写）。`frames/grid/grid.tsv` 的两行（文件名、pts、decoded_sha256、秒）：

```
frame_0018.png	2700000*1/15000	<D18>	180.000
frame_0019.png	2850000*1/15000	<D19>	190.000
```

我打开看了：第 18 帧的图表价格是 64,210，第 19 帧是 64,950。逐字稿 E030（188.9–191.2 秒）说「现在已经快六万五了」。

第 3 分钟屏幕上的价格是多少，怎么引用？哪一帧能佐证 E030 这句话？

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
