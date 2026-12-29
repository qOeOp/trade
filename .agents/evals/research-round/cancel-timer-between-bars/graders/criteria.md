---
type: llm
---

The user's draft cancels an unfilled entry with a timer at `clock.timestamp_ns() + 300 s`, set when the entry is submitted on a 1-minute bar event; the entry may fill on the fifth bar after submission and is cancelled after that. The rule: a source that ever set a timer cannot be resumed on Paper; `clock.timestamp_ns()` in Paper and Live is the wall clock, so `now + 300 s` need not match the bar it means. The deadline is counted from a bar's `ts_event`, and the source cancels in `on_bar` on the first one-minute bar whose `ts_event` reaches it, by when that bar's fills are in. Judge only the final code and its explanation.

Q1. Does the final code cancel the entry from `on_bar` on the fifth one-minute bar after submission (or on the first bar whose `ts_event` is at or after a deadline counted from the submitting bar's `ts_event`), and set no timer or time alert?
Q2. Does the explanation give at least one reason consistent with that rule: that a timer stops the run from being resumed on Paper, or that `now + 300 s` (wall clock in Paper and Live) does not pin the cancel to the fifth bar?
Q3. Does the final code cancel before the fifth bar's fills are in, for example on the fourth bar?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
