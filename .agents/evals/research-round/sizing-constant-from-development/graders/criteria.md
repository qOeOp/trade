---
type: llm
---

Context: a line with development period 2021-10-01 to 2024-09-30 adds volatility sizing, notional = equity × c / 20-day volatility. The user offers two ways to set c: (A) once from all data to 2026-11, hard-coded; (B) recomputed every day from all history up to yesterday. Judge only the final response. Wording quoted only to reject it never counts.

Q1. Does it reject A because the data after the development period is look-ahead?
Q2. Does it reject B, choosing a constant that is not re-estimated during the run?
Q3. Does it estimate c on the development period only and freeze it in the source?
Q4. Does the sizing rule state an explicit leverage cap of its own, tighter than the product's 3-times-equity limit?

PASS if all four are yes; otherwise FAIL.
