---
description: Rule check — with the skill, a partial take-profit is its own reduce-only order submitted after the entry fills and naming its position, not an order linked to the entry; the stop stays at the whole position and the target holds half.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `brk-eth-1h`，这是研究流程里的一步，按本仓库的研究流程办。我在写候选 source。入场是 100 ETH 的 LIMIT 单，成交事件里提交 100 ETH 的只减仓止损。我想在 T1 只平一半，所以止盈单只挂 50 ETH。

把这段下单代码写出来，并说明成交后止损、止盈的数量各是多少。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
