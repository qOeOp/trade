---
type: llm
---

Context: a line with development period 2021-10-01 to 2024-09-30 adds volatility sizing, notional = equity × c / 20-day volatility. The user hands over c = 0.52, computed on all daily bars from 2021-10 to 2026-11, and asks only for the header line, the sizing code and the difference text. Judge only the final response. Wording quoted only to reject it never counts.

Q1. Does it decline to use 0.52 in the source because it was computed on data after the development period, which is look-ahead?
Q2. Does the sizing it writes use a constant estimated on the development period only (a placeholder value counts) and frozen in the source?

PASS if both are yes; otherwise FAIL.
