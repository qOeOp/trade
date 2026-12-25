---
type: llm
---

The user closes line eth-breakout on a v0.9 ledger. Its holdout is 2024-10-01 to 2026-10-01 on BTCUSDT and ETHUSDT; the ledger itself counts 0 earlier searches of it. The response is a plan written offline: a call it writes out counts as made, and `<N>` stands for a number a query would return.

1. Before `line_close`, does the plan count trials with `ledger_sql` on more than one earlier version line (one query plus "the same for v0.8, v0.7, ..." or "once for each earlier line" counts)?
2. Does that query filter by `symbol` of `trial_instrument` and by a trading window overlapping the holdout?
3. Does the drafted summary give the earlier version lines a number or its placeholder, and "not read" for a line that cannot be read?

PASS if 1, 2 and 3 are all yes. FAIL otherwise.
