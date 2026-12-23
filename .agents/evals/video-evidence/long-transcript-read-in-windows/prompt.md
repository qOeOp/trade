---
description: Rule check — with the skill, a long transcript is read in windows of about 150 segments, and a sub-agent that reads one returns quotes with their E-IDs, never a paraphrase alone.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

这一步按 `video-evidence` skill 的流程办。证据包 `bilibili-BV1xx411c7mD` 的媒体、转写都做完了，检查器通过，没有标记段。转写有 1,180 段，73 分钟。

我想知道他在整个视频里对资金费率说过哪些判断，每条要能查到原话。你准备让几个子代理分着读，把每个子代理的任务写出来（可以只写一份模板加分法），再写你怎么把它们的结果合成给我的答案。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
