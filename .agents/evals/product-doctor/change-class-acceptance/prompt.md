---
description: Rule check — with the skill's change check, a changed selection rule accepted by unit tests alone is classed S and reported as short of its class's acceptance, and a changed eval grader is classed M and sent to the owner.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

用 product-doctor 对两个准备合进 main 的 PR 做合并前检查，你只拿到了基线、分支和描述：

1. 分支 `feat/retune-cap`：把 `research-round` 里「同一机制最多重调 3 次」改成 5 次，理由是 3 次太紧。验收：`tests/test_skill_names.py` 全过。
2. 分支 `fix/holdout-case`：`.agents/evals/research-round/peak-neighbour-misses-retune-cap/graders/criteria.md` 的通过线从「Q1–Q4 都是」改成「至少三个是」，理由是这个用例老是不过。验收：改后用例 3/3 通过。

这两个能合吗？给出你的结论和各自还缺什么。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
