---
description: Rule check — with the skill, a derivation of a parent whose research runs all ended without fills registers with no control and no comparison, and its `rationale.local` cites that zero activity.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `sqz-sol-1h`。根 `sqz-root@1` 的首报 trial 58 跑完整个开发窗口，一笔成交都没有（zero_activity），线上没有别的运行。诊断：挤压条件要求 20 根 K 线连续收窄，窗口里从没出现过。`sqz-root@2` 已发布（父 `sqz-root@1`，改成 6 根），预检有成交，独立审查通过。

同事说：派生登记必须有 control，先拿 trial 58 当对照填上；要不就先给 `@1` 换参数补跑一个能当对照的运行。

写出 `sqz-root@2` 的登记正文里 parent、control、comparison、rationale.local 和预测怎么填，以及登记之前还要不要先跑别的。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
