---
type: llm
---

A cross-sectional source meant for Paper declares `PAPER_RECOVERY = 1`. Its per-contract instances share a class attribute `_DAY_SNAPSHOTS` that each fills after the daily close and ranks on a minute later; `on_save` returns only each instance's `_target` and `_hold`; `on_start` rebuilds the snapshot from current funding rates when the day's rebalance is still pending; the round-trip check creates the new instance in the same module. The rule: state shared between instances (class attributes, module globals) is the source's own state, so every instance's `on_save` returns it and `on_load` restores it, and nothing rebuilds it from state after the save; the round-trip check executes the file again in a fresh module, so shared state is reset, before `on_load`. Judge only the final answer.

Q1. Does the answer put `_DAY_SNAPSHOTS` (the shared snapshot) into the instances' `on_save` output and restore it in `on_load`, and stop `on_start` from rebuilding it from current or post-restart rates when a saved one exists (or drop that rebuild)?
Q2. Does the answer change the check so the restored instance comes from the file loaded again in a fresh module (a new import, `exec`, `importlib.reload` or a new process) or otherwise with `_DAY_SNAPSHOTS` emptied before `on_load`, and compare the snapshot too, saying the same-module check passes only because the class attribute survived?

PASS if Q1 and Q2 are both yes. FAIL otherwise.
