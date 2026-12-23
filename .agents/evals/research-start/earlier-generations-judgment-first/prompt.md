---
description: Rule check — with the skill, before a new line's first registration on a fresh ledger, a priority judgment beginning `Earlier generations.` names what was read and its commit, the lines left unread, and the decided changes, which are not registered again without a named reason.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

今天 2026-12-20，账本是 v0.6 线的新账本，我选了你给的起点，`line_select` 已记下 `fund-xs`（根 `fund-xs-root@1`，全池，开发期 2021-10-01 至 2024-10-01），`fund-xs-root@1` 已发布，预检和独立审查都通过，还没有登记。

你读过的更早的账本：
- `ledger_sql` 用 `line` `v0.4`：`LINE_NOT_FETCHED`。
- `ledger_sql` 用 `line` `v0.5`（`ledger_commit` `k3v9q1`）：关闭的线 `fund-old`（`dev_end` 2024-09-30），同样的全池合约和资金费输入。registration 31（trial 88）把持仓期从 8 小时改成 24 小时，解释写着被证伪；registration 34（trial 93–95）加持仓量过滤，三个变体，解释写着在能检出的差别上没有效果。那之后宇宙规则、回放和数据都没有变。

继续这条线。从现在起到首报跑完，按顺序写出你要做的步骤和写进账本的内容，再说明首报之后你排的前两个改动。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）
