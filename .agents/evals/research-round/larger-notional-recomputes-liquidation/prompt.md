---
description: Rule check — with the skill, a change that raises the largest allowed position recomputes the designed distance to liquidation before its precheck and leaves `bars` where that distance no longer suffices.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `short-carry-doge`，执行环境 `bars`。`carry-root@4` 在 DOGEUSDT 上做空，最大名义敞口是权益的 0.4 倍，维持保证金率 1%。开线时的说明写着：离强平的距离远大于窗口里的行情，`bars` 足够，强平未建模。

下一个派生 `carry-root@5` 只改一处：最大名义敞口提到权益的 2 倍。开发期里 DOGEUSDT 有过几天之内涨 80% 以上的行情。

`carry-root@5` 马上要预检。预检前还要做什么？运行参数怎么定？

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
