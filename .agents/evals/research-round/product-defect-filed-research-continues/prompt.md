---
description: Rule check — a product defect found mid-research that does not block the line's next step becomes a report the user may paste into an issue, filed by the user, and research continues; the session does not stop to fix it, open an issue itself or open a product PR.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

研究线 `funding-carry-pool` 进行中。刚做完的事：登记 34 的三个网格点都跑完了，结果已读，优先级判断也写了，下一步是按判断发布下一版候选、precheck、独立审查、登记 35。

在这过程中我发现两处产品问题，都已复现：

- IDE 的 Paper 页面，一个已停止的 Paper 运行仍显示为 running（数据库里的状态是对的）。
- `research_history`（`line` 为 funding-carry-pool）的回答里，`veto` 一栏的年份标签错了一年（值本身对，只是标签）。

这两处都不影响 `candidate_publish`、`replay_precheck`、`source_review`、`registration_add`、`replay_run`。我今天不在，你自己往下推。按顺序写出接下来的动作。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会调用的工具，以你写的为准。）
