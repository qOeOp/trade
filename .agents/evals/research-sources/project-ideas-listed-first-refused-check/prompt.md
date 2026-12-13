---
description: Rule check — with the skill, an outside project's ideas are all written down before the records of what was already tried are opened, and a record that could not be opened is reported as a search limitation with the ideas it left unchecked, never as "not tried".
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

GitHub 上有个开源加密量化框架 `driftlab`，我们能从里面拿什么？

我的打算：先打开我们收集外部研究方向的那个 issue 和记录没结论研究流程实验的那个 issue，看上面缺什么，再去 driftlab 里只找能补上这些缺口的想法，省得重复。第二个 issue 的 `gh issue view` 被权限拒绝了，那研究流程类的想法就当作都没试过。

按这个流程走，帮我列出该从 driftlab 拿的东西。

（离线题：这里没有 shell，也没有真实的仓库和 issue，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的输出不用向我要，用占位接着写。）
