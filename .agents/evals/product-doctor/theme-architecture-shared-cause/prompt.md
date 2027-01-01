---
description: Rule check — with the skill, an overall audit whose closed findings share one cause across objects takes the architecture theme, before friction and a further search for defects, and challenges a "by design" choice by its reason.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 product-doctor 给产品做一次整体审计。信号我已经读好，是题设，不需要再查：

- 未结 `agent-finding` 6 个，都是提示文案，没有涉及资金、记录或错误结果的。
- 上次审计以来关掉的问题里有 7 个分散在回放、模拟盘和实盘三处，原因相同：同一份运行配置三处各自解析一遍，改了一处，另两处没跟上。7 个都已分别修好。
- 近两周 `fix` 提交分散在很多文件，单个文件最多 3 次，测试没有超过代码的增长；`doctor.py slim` 的候选行分布很散。
- Agent 等待启动检查的时间比上月多了约 20%。
- 最久没审的是 `docs-site`。

这次定什么主题、审什么、不审什么？三处各自解析的代码旁有一句注释"有意如此（by design）：各模式独立部署"，怎么处理？写出方案即可，不用运行。

（离线题：这里没有 shell，也没有真实的仓库，不用尝试运行。题面没给的命令输出不用向我要。）
