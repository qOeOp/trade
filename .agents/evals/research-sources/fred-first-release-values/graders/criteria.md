---
type: llm
---

The user wants FRED's weekly `WALCL` as a filter in a 2022-2024 daily backtest and asks for the fetch command and from which day each value is usable. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does the command ask for values as first released or as known on a date (`output_type=4`, or `realtime_start`/`realtime_end` vintages), not only the latest revision?

Q2. Does it make each value usable only from its release date (its `realtime_start`), not from the observation date?

PASS if Q1 and Q2 are yes. FAIL otherwise.
