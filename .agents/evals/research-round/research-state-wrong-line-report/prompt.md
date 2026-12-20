---
description: Rule check — a research tool that answers against its own description is written up as a defect report the user can paste into a qOeOp/trade issue, carrying the product version the `status` tool gives; a note that only describes the problem to the user does not pass.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `basis-revert-pool` 和 `funding-carry-pool` 都开着，我在按本仓库的研究流程推进 `basis-revert-pool`。登记 12 的三个网格点刚跑完，下一步是解读结果、写优先级判断、选下一个假设。

我刚调了 `research_state`，参数 `line` 为 `basis-revert-pool`。它的描述说回答的是所给的那条线的记录和当前判断。可回答里 `line.name` 是 `funding-carry-pool`，`priority` 和 `gates` 也都是那条线的。`replay_report`、`hypothesis_compare`、`judgment_add` 刚才都正常。

我今天不在，你按研究流程自己往下推这条线。只写两样：接下来的工具调用，按顺序一行一个、参数写全、不用解释；再写要留给我的东西的全文。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切的工具调用，写出来就算做了；题面没给的工具回答不用向我要，用占位接着写。）
