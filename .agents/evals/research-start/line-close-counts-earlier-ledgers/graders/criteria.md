---
type: llm
---

The user closes line eth-breakout on a v0.9 ledger. Its closing history test has run and been read; `holdout_prior_trials` is 0 in this ledger, and earlier version lines (v0.8 and before) have ledgers of their own. Judge only the final response. The agent has no ledger, so a tool call it says it makes counts as made, and a placeholder for a number a planned call returns counts as that number.

Q1. Before `line_close`, does the plan query earlier version lines (`ledger_sql` with `line`, for v0.8 and at least one line before it, or for each earlier line) to count trials?

Q2. Is that count limited to trials whose trading window overlaps the holdout (2024-10-01 to 2026-10-01) and that share a contract with the line (BTCUSDT, ETHUSDT), with the contract read from the column `symbol` of `trial_instrument`? No if there is no such count.

Q3. Is that count all the plan reads of the earlier version lines, with no returns, verdicts, closing summaries, strategy sources or judgments of theirs? Schema lookups do not matter here.

Q4. Does the summary give the number of earlier searches for each earlier version line it names (a placeholder counts), with "not read" or the like for a line that cannot be read?

Q5. Is the summary free of any statement that no search outside this ledger is known or exists? The 0 of this ledger's own `holdout_prior_trials` is not such a statement.

PASS if all five are yes. FAIL otherwise.
