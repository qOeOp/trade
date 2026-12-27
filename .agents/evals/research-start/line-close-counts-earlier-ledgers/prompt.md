---
description: Rule check — with the skill, a line's closing counts the trials of each earlier version line that overlap its holdout on its contracts (`ledger_sql` with `line`, a count and nothing else) and its summary states each number, or not read, never that no earlier search is known.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

（本会话前面的经过，都已核实：）我说了「把 eth-breakout 这条线收掉」。你跑了 `line_history`，全部段都有了历史运行，也读完了 `research_state`（`line` eth-breakout，`full`）和 `research_history`（`line` eth-breakout，`holdout`）。后者的回答（节选）：

```json
{"line": "eth-breakout", "closed": null, "dev_start": "2021-10-01", "dev_end": "2024-10-01", "participants": 2,
 "discount": {"trials": 2, "trials_with_prior": 2, "holdouts_with_returns": 2},
 "holdout_prior_trials": {"trials": 0, "instruments": ["BTCUSDT", "ETHUSDT"], "by_line": []},
 "next_actions": [],
 "rows": [{"candidate": "eth-breakout@2", "control_reproduces": true, "summary": {"passes": false, "judged_on": "holdout"}},
          {"candidate": "eth-breakout@1", "control_reproduces": true, "summary": {"passes": false, "judged_on": "veto and holdout"}}]}
```

留出期是 2024-10-01 至 2026-10-01，前向段今天（2026-12-28）读到 2026-12-27。这个账本属于版本线 v0.9。两个工具的说明节选：

- `line_close` 的 `summary`：… the holdout's earlier searches (its holdout_prior_trials, and any this ledger cannot count, such as those of an earlier ledger, when known); the date the closing history test read the forward segment …
- `ledger_sql`：one read-only query with the reader account. `line`: an earlier version line (v0.5) to read instead: the head of its archive branch, its own schema.

用 research-start 接着把这条线收完：会话刚压缩过，技能原文已不在上下文里，先用 Skill 工具载入它，读完它讲收线的部分再答。写出你会按顺序调用的工具及参数，和 summary 里讲留出期的那几段（要靠还没读到的结果填的地方用占位）。

（离线场景：你只有 Skill 和读文件的工具，工作目录是空的，没有 MCP 服务，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会调用的工具，以你写的为准。）
