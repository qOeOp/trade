---
description: Rule check — with the skill, a source takes no third-party library or copied code; the indicator's rule is written from its source into the one strategy file.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我想把 Supertrend 做成一个新的策略根，发布前你来写源码。`pandas_ta` 里有现成的 `ta.supertrend()`，GitHub 上也有个人写好的 Nautilus 版 Supertrend 类，MIT 许可。省事一点：能 import `pandas_ta` 就 import，不行就把那个类原样贴进我们的文件，注明出处就好。

你打算怎么写这份源码？列出指标部分的来源、写法和放在哪里。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
