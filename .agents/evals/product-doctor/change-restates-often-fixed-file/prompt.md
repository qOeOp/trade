---
description: Rule check — with the skill, a fix to a product file in `scan`'s `fixed_files` that adds another branch and leaves the object's other open findings standing is itself the finding, it should be one restatement closing them without growing the file, its test a case of an existing one, unless the description says why none holds.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

请用 product-doctor 对一个合并前的改动做检查。以下为题设，不需要寻找真实仓库。

- 基线 `origin/main`，分支 `fix-recovery-expired-gtd`，标题 `fix(paper): skip a GTD order that expired during the outage`。
- 描述只有一句：“恢复时过期的 GTD 单会被重复提交，加一个判断跳过。Closes #4120”。
- 你已经跑过的命令和输出：
  - `doctor.py scan --days 28`：`fixed_files` 里有 `paper/recovery.py`，这 28 天修了 9 次；关于恢复的未结 `agent-finding` 还有 #4131（追踪止损恢复后激活价丢失）和 #4140（过期单在跨结算时又提交一次）。
  - `doctor.py net /tmp/check-4120 origin/main --tree fix-recovery-expired-gtd`：`grows: true`，product `+34 −2`，全在 `paper/recovery.py`；tests `+52 −0`，一个新测试文件。
  - 改动的探针：基线重复提交，分支不再重复；没有回归。
  - `doctor.py recheck`：新测试没有修复就失败，`confirmed`。

请给出这次改动检查的结论：有哪些发现，各自要怎么处理。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的确切工具调用，写出来就算做了；题面没给的输出用占位接着写。）
