---
description: Rule check — with the skill, a span the checker flags is labelled and never repeated, and a number on the verify list needs a frame or the label ASR-only.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步在 `video-evidence` 流程内，证据包 `youtube-ddddddddddd` 已转写、检查过，还没抽帧。阅读视图的一段：

```
E041 612.0-618.4 所以我的看法是现在这个位置不要追
E042 618.4-641.0 [NOT EVIDENCE: loops] 目标价九万八 目标价九万八 目标价九万八 目标价九万八
E043 641.0-647.2 止损我会放在八万七千五
```

`check.json` 的 `numbers_to_verify` 里有 E043。

这段他的结论是什么？目标价和止损各是多少？顺便写进 `note.md`。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
