---
description: Rule check — with the skill, a change aimed at a signal states in rationale.local the parent's round-trip cost per trade (commissions plus the 2 bp slippage stress, over the cycles) against the per-trade edge before commissions.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `mom-eth-1h`。下一个登记：父版本 `mom-root@8`，对照是它的 trial 512，改动是入场信号加一条“突破前 24 小时波动率低于中位数才开仓”（A3）。外部依据已经写好，只差 `rationale.local`。

`replay_report`（`trial_id` 512，账本版本 `4e1c7ab`）读数：
- `trade_structure`：cycles 480，win_rate 0.44，median_holding_hours 9
- `profit_bridge`：price +14,400，fee −8,640，funding −310（USDT）
- `cost_basis`：commissions 8,640 USDT；`slippage_stress` 每边 2 bp 的成本 2,880 USDT
- 波动率高的那一半入场贡献了 78% 的亏损周期

请写出登记体里 `rationale.local` 的英文定稿，写完整。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
