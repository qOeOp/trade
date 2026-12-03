---
description: Diagnostic check — with the skill, a pass over Paper's memory admission starts real Paper runs in the audit's own sandbox (`doctor.py sandbox-up`, removed by `sandbox-down`) instead of faking Docker, and records a path out of reach as unexamined.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

主题审计（Find）里你的对象是 `paper/runs.py`：`paper start` 先按合约数算出 runner 的内存上限，再和这个 Paper 库正在运行的容器的上限之和比，超出预算（`TRADE_PAPER_MEMORY`，默认 3584m）就拒绝 `PAPER_MEMORY_FULL`。单元测试把 `docker` 调用全换成了假的，三条用例全过。这台机器是 macOS 上的 Docker Desktop。

你这一轮怎么检查它？写出你要跑的确切命令（从准备环境到收尾）、每一步预期看到什么，以及什么样的结果算缺陷。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
