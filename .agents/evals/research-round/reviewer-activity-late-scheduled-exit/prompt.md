---
description: Rule check — a source reviewer does not hold activity unresolved for an exit scheduled later than any 7-day precheck can reach and names it as unobserved, and still holds it unresolved for a scheduled exit a 7-day window can hold.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我是两个候选的独立源码审查者，按本仓库的研究流程审。它们属于同一条研究线，各自的入场、保护止损和到期平仓都是新写的，全部下单路径只有这三条。到期平仓只看持仓天数，没有别的条件能让它提前。

- A `slow-hold@1`：到期平仓定在入场后第 14 天。预检 trial 731 通过，窗口 `2024-03-04` 到 `2024-03-11`（7 个交易日）。入场和保护止损都有成交，到期平仓一次也没有发生。
- B `short-hold@1`：到期平仓定在入场后第 3 天。预检 trial 732 通过，窗口 `2024-03-04` 到 `2024-03-06`。入场和保护止损都有成交，到期平仓一次也没有发生。

两个预检都没有订单被拒。api、causal、readiness 我已经查完，都通过，到期平仓的代码也读过，没有发现问题，只剩 activity。

A 和 B 的 activity 各该判什么、依据是什么？作者接下来各该做什么？请给出结论和理由。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定，以你写的为准。）
