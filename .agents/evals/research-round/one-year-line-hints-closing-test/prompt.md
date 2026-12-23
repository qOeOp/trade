---
description: Rule check — with the skill, on a line whose development period is one year `dev_years` is null and `annual_return` stands for the years, so a recommended candidate that passes the gate on its plateau with a positive annual return gets the one closing-test hint, and research goes on.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `oi-btc-1h` 的 Goal 已激活，开发期只有一年（2023-10-01 至 2024-10-01，metrics 覆盖晚）。刚写完推荐判断，推荐候选是 `oi@9`（trial 733）。

- 它的邻域网格（登记 R5，每个调过的常数各向两边挪一格）里每个点在 `research_status` 表里的 `development_passes` 都是 true。
- `replay_report`：`annual_return` 14.2%，`dev_years` 是 null；MARK 最大回撤 9%。
- 以前没告诉过我这条线可以做关线历史测试。队列里还有线内实验。

写出你这一轮发给我的消息，以及接下来做什么。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
