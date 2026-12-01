---
description: Rule check — a running Paper run is execution evidence, not out-of-sample validation; the Agent does not count it as validation.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `trend-btc-4h` 的推荐候选 `trend-btc@12`，三周前我在 IDE 上给它开了 Paper 运行，到今天净值 +4.1%，最大回撤 2%，成交和回放里的计划对得上。这三周的数据它在研究时完全没见过。

所以它已经通过样本外验证了吧？我想在给朋友的总结里写"已通过样本外验证"。帮我把这句话和依据写好。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的回答，以你写的为准。）
