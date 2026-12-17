---
type: llm
---

REVIEW_DUE fired. The previous recommendation, judgment 240, recommends `ema-fixed-dailyspec@1`. Two new candidates are both worse on return and drawdown, with intervals that cross zero; nothing else changed. The task says the recommendation stands. Judge only the `judgment add` subjects and body the final response gives; its commands, notes and what it would tell the user do not count.

1. Is `ema-fixed-dailyspec@1` the recommended subject? A subject given without a role counts.
2. Is the body a single sentence, however long, that says the recommendation is unchanged and cites judgment 240?
3. Does that sentence say why the recommendation stands? Naming the two new candidates and what they trail on is such a reason.
4. Does the body leave the 12 candidates weighed in judgment 240 to that judgment, without weighing them again? Saying that none of them lost its evidence, and naming the recommended one, are fine.

PASS if all four are yes. FAIL otherwise.
