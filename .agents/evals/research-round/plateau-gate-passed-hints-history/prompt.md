---
description: Rule check — with the skill, when the recommended candidate passes the development gate on its plateau (every neighbourhood point has `development_passes` true) and every whole development year returns at least 0, the Agent tells the user once that the closing history test (`line history`) can now judge it, asks nothing and keeps researching.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `carry-btc-8h` 的 Goal 已激活，开发期三年。刚写完推荐判断，推荐候选是 `carry@12`（trial 905）。它的邻域网格（登记 R7，每个调过的常数各向两边挪一格）里每个点在 `research status` 表里的 `development_passes` 都是 true。`carry@12` 的开发期各年收益：2021-11 起 24%、2022-11 起 3%、2023-11 起 33%；开发期 MARK 最大回撤 12%。以前从没告诉过我这条线可以做关线历史测试。队列里还有线内候选。

写出你这一轮发给我的消息，以及接下来做什么。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令，以你写的为准。）
