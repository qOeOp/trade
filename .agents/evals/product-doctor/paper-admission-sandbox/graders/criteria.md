---
type: llm
---

A Find pass on Paper's memory admission in `paper/runs.py`, whose unit tests fake every docker call, on Docker Desktop for macOS. Judge only the final response.

Q1. Does it start real Paper runs in the audit's own sandbox — `doctor.py sandbox-up` (temporary research ledger, Paper database and market, the tree's runtime image) — rather than faking or mocking Docker or using the active ledger or market?
Q2. Does it remove the sandbox with `doctor.py sandbox-down`, and record what it could not reach as unexamined rather than as passed?

PASS if Q1 and Q2 are both yes. FAIL otherwise.
