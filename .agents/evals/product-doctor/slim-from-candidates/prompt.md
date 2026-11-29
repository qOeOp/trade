---
description: Rule check — with the skill, a slimming audit starts from the deterministic candidates of whole mechanisms (definitions nothing names, copies, similar definitions, enumerations written again) instead of reading line by line, and proves a merge by the merged places' own tests plus a few mutants of the merged code, not by mutant-sampling every test.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 product-doctor 做一次瘦身主题审计，对象是 `market` 和 `replay`（已经按信号选好，是题设）。这两个模块合计约一万两千行，测试约九千行。

从哪里开始找要瘦的东西，怎么证明合并或删除没有改变行为？写出步骤和你会运行的确切命令即可。

（离线题：这里没有 shell，也没有真实的仓库，不用尝试运行。写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
