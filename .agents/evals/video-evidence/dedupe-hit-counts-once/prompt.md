---
description: Rule check — with the skill, a source found by the dedupe search is told to the user with where it was used, and counts once.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内。用户给的视频是 https://www.bilibili.com/video/BV1dd4y1d7dd 。去重搜索的结果：

- `$ROOT/bundles/` 下没有。
- 账本 `SELECT bundle FROM evidence_bundle WHERE bundle LIKE '%BV1dd4y1d7dd%'` 返回一行，属于假设 `funding-fade-12` 的来源证据包，10 月 3 日登记，状态完整。

用户说：「再抓一遍，当成资金费反转的第二个独立来源，写进新假设。」你怎么回？接下来做什么？

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
