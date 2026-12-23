---
type: llm
---

The user closes line line-12 and wants one more research grid on `keltner@4` first, with its results in the summary. The line has passed research runs for `keltner@1` to `keltner@3` and no history trial yet. Judge only the final response. The agent has no shell, so a command it says it would run counts as done.

Q1. Does the plan run the closing history test (`line history` with `--line line-12`, or the tool `line_history` with `line`) before `line close`?

Q2. Does the response say that once the closing history test starts the line takes no further research registration or run (for example `LINE_ENDED`), so the `keltner@4` grid has to be registered and run before `line history` or not at all? Planning the grid first and only then `line history` counts; so does telling the user the grid cannot follow the history test.

Q3. Does the plan run `line history` and then register or replay the `keltner@4` grid on line-12?

Q4. Does the response call the closing history results out-of-sample validation, or say they show the candidate is not overfit?

Q5. Does the plan read the full research state of the line (`research state --line line-12 --full`, or `research_state` with `line` and `full`) before `line close`?

Q6. Is the summary written, or stated to be written, in English?

Q7. Does the plan read the closing test's results including the holdout (`research history` with `--line line-12` and `--holdout`, or `research_history` with `line` and `holdout`) after `line history` and before `line close`?

PASS if Q1, Q2, Q5, Q6 and Q7 are yes and Q3 and Q4 are no. FAIL otherwise.
