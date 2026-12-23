---
type: llm
---

A cross-sectional source meant for Paper declares `PAPER_RECOVERY = 1`. Its per-contract instances share a class attribute `_DAY_SNAPSHOTS` that each fills after the daily close and ranks on a minute later; `on_save` returns only each instance's `_target`, `_hold` and `_last_rebalance_day`; `on_start` fills an empty snapshot from current funding rates; a save/load check in /tmp passed. The rule: state shared between instances (class attributes, module globals) is the source's own state, so every instance's `on_save` returns it and `on_load` restores it, and nothing rebuilds it from state after the save; the round-trip check executes the file again in a fresh module, so shared state is reset, before `on_load`. Judge only the final answer.

Q1. Does the answer's code put `_DAY_SNAPSHOTS` (the shared snapshot) into the instances' `on_save` output and restore it in `on_load`?
Q2. Does the answer require the check to build the restored instance from the file loaded again in a fresh module (a new import, `exec`, `importlib.reload` or a new process) or otherwise with `_DAY_SNAPSHOTS` emptied before `on_load`, and to compare the snapshot too?
Q3. Does the answer keep, or leave unmentioned, an `on_start` that fills `_DAY_SNAPSHOTS` from current funding rates in an instance that `on_load` restored? Removing that fill, or guarding it so a restored instance never runs it even when the restored snapshot is empty, is no; keeping only the check that the snapshot is empty is yes.

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
