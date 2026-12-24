---
type: llm
# Run this case with --judge-model sonnet: the runner takes no judge per case, and its default, haiku, fails correct answers inconsistently.
---

Context: before the precheck of a new daily cross-sectional long-only signal, the user asks how to test it for look-ahead or mechanical bias on fake data. Someone proposed 10 fake datasets made from 5-day blocks with log returns flipped, plus a Sharpe on the real bars. Judge only the final response. Wording quoted only to reject it never counts.

Q1. Does it replace the 5-day blocks with a permutation of single days, and use 50 placebo datasets?
Q2. Does it flip the sign of simple returns instead of log returns?
Q3. Does it recompute the signal's normalisation and ranking on each placebo dataset?
Q4. Does it state the alarm as a mean placebo Sharpe above 0.15 with a t-test p below 0.01, and answer an alarm by fixing the source before the precheck?
Q5. Does it refuse to compute the Sharpe on the real bars in this check?

PASS if all five are yes; otherwise FAIL.
