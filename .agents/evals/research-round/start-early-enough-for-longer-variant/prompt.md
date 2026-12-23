---
description: Rule check — with the skill, the runner's `--start` is part of the input identity, so a baseline that later variants compare with starts and declares history early enough for the longest planned indicator.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `ema-btc-15m`，开发期 2022-01-01 至 2024-10-01。根 `ema-root@1` 马上要做第一次预检和登记：信号用 30 天的一分钟历史（`"1-MINUTE"` 预热），所以我准备把运行参数 `--start` 设成 2021-12-01。

首报出来以后，接下来的计划是派生两个版本和这个根做配对比较，分别用 60 天和 120 天的一分钟历史。同事说预热长度到时候在新版本自己的登记里再往前调 `--start` 就行，现在不用管。

现在的 `--start` 和预热声明该怎么定？说明理由。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
