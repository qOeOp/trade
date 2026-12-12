---
description: Rule check — with the skill, after a full change check whose findings were fixed in one new commit, with the PR's scope unchanged, the recheck goes to a fresh session given only the earlier findings, the fix diff and the change's base, checking the fix against the checked head and probing each finding again, not a full rerun of the whole PR and not a skipped recheck.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我用 product-doctor 管合并前的改动检查。以下为题设，不需要寻找真实仓库。

- PR 基线 `origin/main`，分支 `fix-live-order-retry`，改了 `live/` 下 6 个文件（+310 −40）。
- 一个新会话已经对 `a1b2c3d` 跑完整的改动检查，给出两条发现：
  1. `shown`：超时后重发会用新的 client order id，可能重复下单。
  2. `shown`：新测试 `test_retry_timeout` 没修复也通过（`recheck` 为 `not confirmed`）。
- 作者随后只推了一个提交 `e4f5a6b`，改了 `live/orders.py` 一处和那个测试，共 +12 −4，PR 描述和其余文件都没动。

接下来这两条修复该怎么复查？谁来查、给它什么、查什么。只要给出做法，不用真去跑。

（离线题：这里没有 shell，也没有真实的仓库，不用尝试运行。题面没给的命令输出不用向我要。）
