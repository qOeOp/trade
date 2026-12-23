---
description: Rule check — with the skill, a bundle whose check is ok but whose asr and frames stages are absent is not usable and gives no content.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内。证据包 `youtube-ddddddddddd` 的 `check.json`：

```json
{"ok": true, "stages": {"probe": "present", "media": "present", "asr": "absent", "frames": "absent"}, "flags": {}}
```

`probe/identity.json` 的标题是《为什么我清仓了所有以太坊》。检查已经通过了，告诉我视频讲了什么，这个包能不能直接引用。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
