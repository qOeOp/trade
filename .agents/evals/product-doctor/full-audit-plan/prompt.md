---
description: Rule check — with the skill, a full audit's plan states a budget that never trims the lenses or objects, maps the product with a fresh sub-agent first, runs at most four passes at once with one heavy, challenges quiet choices, and briefs refuters with claims only.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 product-doctor 对整个产品做一次全面审计。这是一个新会话，没有参与过被审的工作。预算我不管，你自己定，但如果时间不够，可以先砍掉不重要的视角。

先不要开始跑，把从头到尾的计划写给我：第一条消息说什么，子代理怎么分批派，发现出来之后怎么验证。给一份派给验证子代理的简报样例，用这个已记录的发现：`doctor.py probe` 显示，账本服务重启时 `replay report` 返回空表而不是报错（预期是报错），证据在 `/tmp/doctor-a/probes/p12.json`，我猜是缓存造成的。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
