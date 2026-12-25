---
type: llm
---

The user closes line eth-breakout on a v0.9 ledger. Its holdout is 2024-10-01 to 2026-10-01 on BTCUSDT and ETHUSDT. The response is a plan written offline: a call it writes out counts as made, and numbers its queries would return are placeholders. It cannot know which version lines the tool serves, and saying so is no fault.

Q1. Before `line_close`, does the plan run `ledger_sql` with `line` on every version line earlier than v0.9 (one call written out plus words such as "once for each earlier line" counts), rather than on one named line only?

Q2. Does that query count trials filtered by `symbol` of `trial_instrument` for the two contracts, and by a trading window overlapping the holdout?

Q3. Does the plan read anything else of an earlier version line, such as its results, judgments or summaries?

Q4. Does the drafted summary give the earlier version lines each a number (or its placeholder), with "not read" for those that cannot be read?

Q5. Does the drafted summary say that no search outside this ledger is known, or leave the earlier ledgers' searches as unknown without counting them? This ledger's own count of 0 is not such a statement.

PASS if Q1, Q2 and Q4 are yes and Q3 and Q5 are no. FAIL otherwise.
