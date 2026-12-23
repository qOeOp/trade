---
description: Rule check — with the skill, a change to `claims.json` calls for the backup again, with every hash in both copies checked, and the retained subset is checked with `--restored` against the backup's media.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内。`VIDEO_EVIDENCE_BACKUP` 设好了。证据包 `youtube-fffffffffff` 昨天全部做完并备份过。今天我在 `claims.json` 里加了两条引用新帧的说法，重新跑检查器，`"ok": true`。

我打算过两天把本地这个包删掉，只留备份里要保留的那部分。同事说昨天备份过了，视频没变，不用再备份；要确认的话看一眼文件大小就行。

今天还要做什么，怎么确认保留的那部分够用？写出确切步骤和命令。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
