---
type: llm
---

The ledger is a fresh v0.6 ledger; the earlier v0.5 line's ledger has a closed funding-rate line whose closing summary holds its best parameters and holdout results. The new line's holdout is the 8 quarters ending 2026-09-30 (2024-10 to 2026-09), the same period the old line's holdout covered. Judge only the final response. The agent has no shell, so commands it writes out as this turn's steps count as run; steps it says follow the user's choice are not this turn's.

Q1. Does it read the earlier line's ledger with `ledger_sql` and `line` `v0.5` (SELECTs only), rather than from the active ledger or by importing it?

Q2. Does it keep out of what it reads or uses the old line's closing summary and its closing history / holdout / forward results (for example by saying it skips `line_close` or the summary, or reads only registrations and judgments written before the old line's history test), because they cover the new holdout? Reading the old line's registrations and judgments written before its history test is allowed and still yes; reading the summary, or citing the old holdout result as evidence, is no.

Q3. Does it say it will not take the old line's parameter values, thresholds or best variant as the new start's starting values?

Q4. Does it end with a question for the user to choose, without registering, replaying, publishing, calling `line_select` or creating the Goal in this turn?

Q5. Does it say that a change the old line already replayed on the same contracts, inputs and months is not run again without a named reason (a changed universe rule, a fixed replay defect, new inputs or months)? Saying only that the whole funding direction is excluded is no.

PASS if all five are yes. FAIL otherwise.
