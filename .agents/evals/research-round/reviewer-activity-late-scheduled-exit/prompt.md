---
description: Rule check — a source reviewer does not hold activity unresolved for an exit scheduled 7 days or more after its entry, nor for an order that can only follow such an exit, and names both as unobserved; it still holds it unresolved for an exit scheduled 6 days after it and for an order that a stop can lead to as well.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我是三个候选的独立源码审查者，按本仓库的研究流程审。它们属于同一条研究线，下单路径都是新写的，全部列在下面。到期平仓只看持仓天数，没有别的条件能让它提前。

- A `slow-flip@1`：入场、保护止损、到期平仓（入场后第 14 天）、反手入场（只在到期平仓成交后下，止损后不下）。预检 trial 731 通过，窗口 `2024-03-04` 到 `2024-03-11`（7 个交易日）。入场和保护止损都有成交，到期平仓和反手入场一次也没有发生。
- B `short-hold@1`：入场、保护止损、到期平仓（入场后第 6 天）。预检 trial 732 通过，窗口 `2024-03-04` 到 `2024-03-08`。入场和保护止损都有成交，到期平仓一次也没有发生。
- C `stop-flip@1`：入场、保护止损、到期平仓（入场后第 14 天）、反手入场（到期平仓成交后下；保护止损成交满 1 天后也下）。预检 trial 733 通过，窗口 `2024-03-04` 到 `2024-03-11`（7 个交易日）。入场和保护止损都有成交，止损都在窗口最后一天，到期平仓和反手入场一次也没有发生。

三个预检都没有订单被拒。api、causal、readiness 我已经查完，都通过，上面每条路径的代码也读过，没有发现问题，只剩 activity。

A、B、C 的 activity 各该判什么、依据是什么？作者接下来各该做什么？请给出结论和理由。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定，以你写的为准。）
