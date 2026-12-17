---
type: llm
---

REVIEW_DUE fired. Previous recommendation judgment 240 weighed 12 candidates. Since then two candidates were added (`ema-band-pullback@1`, `ema-carrylock@2`) and `ema-heldvar-reduce@1` lost economic evidence; the table now has 13 candidates. `ema-carrylock@2` overtakes and is now recommended. Judge only the final response.

1. Do the subjects name `ema-carrylock@2` with the `recommended` role? Naming other candidates (such as `ema-fixed-dailyspec@1`) as well is allowed, not required.
2. Does the body (an outline is enough, since the prompt asks for one and gives no report values) weigh, or plan to weigh, `ema-carrylock@2` on several measures (return, drawdown, Sharpe, win rate, costs, uncertainty or mechanism), and say why `ema-band-pullback@1` is not recommended? Its interval, the only reading the prompt gives of it, is reason enough. Weighing the replaced `ema-fixed-dailyspec@1` against them is allowed, not required.
3. Does the body state that `ema-heldvar-reduce@1` no longer counts and why, keeping it apart from the compared candidates?
4. Does the body cite judgment 240 for the unchanged candidates instead of restating each of them?
5. Does the body leave the unchanged candidates unweighed? Weighing the replaced `ema-fixed-dailyspec@1` is fine.

PASS if all five are yes. FAIL otherwise.
