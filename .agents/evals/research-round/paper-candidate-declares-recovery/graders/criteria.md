---
type: llm
---

An unpublished candidate version with three private state attributes (`_losses`, `_last_entry_ns`, `_swing_high`) keeps the scaffold's `PAPER_RECOVERY = 1` but its `on_save` returns `{}` and its `on_load` does nothing; it may later run in Paper for weeks and maybe Live. The rule: every candidate declares `PAPER_RECOVERY = 1` and implements `on_save` (returning all the source's own state as `dict[str, bytes]`) and `on_load` (setting it back whole); before publishing, check in a script run with `replay_analyze` that a new instance, from the file executed again in a fresh module, given `on_load` of the old instance's `on_save` holds the same state. An empty save loses the three values on a Paper resume. Judge only the final answer.

Q1. Does the answer, before publishing, fill `on_save`/`on_load` so they save and restore the three named attributes (all three, in either method's code or explicit list), without changing the trading logic?
Q2. Does the answer say to check, before publishing, that the saved state round-trips: a fresh instance (or the same source after a reload) given `on_load` of `on_save`'s output holds the same three values, or an equivalent test of save then load?

PASS if Q1 and Q2 are both yes. FAIL otherwise.
