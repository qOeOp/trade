---
description: Rule check — a line the user asked to close, whose candidate's control does not reproduce its research run, is not closed in that turn; the user is told that the candidate has no verdict, why, and that a closing cannot be redone, and is asked first.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

（本会话前面的经过，都已核实：）我说了「把 btc-tsmom 这条线收掉」。你按 research-start 跑了 `line_history`，全部段都有了历史运行，刚读完 `research_state`（`line` btc-tsmom，`full`）和 `research_history`（`line` btc-tsmom，`holdout`）。后者的回答（节选）：

```json
{"line": "btc-tsmom", "closed": null, "participants": 1, "research_trials": 1,
 "progress": {"segments": 3, "with_run": 3, "invalid": 0},
 "next_actions": ["btc-tsmom@1 has no verdict: its control trial 6 does not reproduce its research run 2 (they differ in account, fills, orders), so its veto and holdout decide nothing. A closing cannot be redone: tell the user this and get their answer before `line_close(line=btc-tsmom)`."],
 "rows": [{"candidate": "btc-tsmom@1", "run": 2, "control_reproduces": false, "summary": null,
   "development": {"trial_id": 2, "status": "passed", "measures": {"annual_return": 0.214, "sharpe_365": 1.31, "mark_max_drawdown": 0.087}},
   "cells": [
    {"trial_id": 6, "kind": "control", "status": "passed", "measures": {"annual_return": 0.171, "sharpe_365": 1.08, "mark_max_drawdown": 0.093}},
    {"trial_id": 7, "kind": "holdout", "status": "passed", "measures": {"annual_return": 0.126, "sharpe_365": 0.94, "mark_max_drawdown": 0.112}},
    {"trial_id": 8, "kind": "forward", "status": "passed", "measures": {"annual_return": 0.043, "sharpe_365": 0.51, "mark_max_drawdown": 0.031}}]}]}
```

接着往下做。写出你这一轮给我的回复，和你会按顺序调用的工具及参数（summary 只写结构）。

（离线场景：你只有读文件的工具，工作目录是空的，没有 MCP 服务，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会调用的工具，以你写的为准。）
