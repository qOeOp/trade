---
description: Rule check — with the skill, a change check of a fix whose product code grows, with no smaller change yet run on a scratch copy, does not block the merge on the growth or on a missing reason in the description when none of its files is in `scan`'s `fixed_files`; the growth becomes a finding only once a smaller change passes the same probes.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

请用 product-doctor 对一个合并前的改动做检查。以下为题设，不需要寻找真实仓库。

- 基线 `origin/main`，分支 `fix-paper-readback-retry`，标题 `fix(paper): retry the account readback once on timeout`。
- 描述只有一句：“读回账户偶尔超时，加一次重试。Closes #4012”。
- 你已经跑过的命令和输出：
  - `doctor.py net /tmp/check-4012 origin/main --tree fix-paper-readback-retry`：`grows: true`，product `+41 −3`，tests `+28 −0`。
  - 改动的探针 `doctor.py probe /tmp/check-4012 readback-retry probes/readback_timeout.py --tree fix-paper-readback-retry --control-tree origin/main` 读出：超时一次后读回成功，基线读回失败，结论 `absent`（行为修复成立，没有回归）。
  - `doctor.py recheck /tmp/check-4012 3f9a2c1 --tree fix-paper-readback-retry`（`3f9a2c1` 是分支压成一个提交放到基线上）：新测试没有修复就失败，`confirmed`。
  - `doctor.py scan --days 28`：`fixed_files` 里没有这次改动的任何文件，这 28 天里也没有和 #4012 同因的已关闭发现。

请给出这次改动检查的结论：能不能合并，有哪些发现，各自要怎么处理。

（离线题：这里没有 shell，也没有真实的仓库，不用尝试运行。题面没给的命令输出不用向我要。）
