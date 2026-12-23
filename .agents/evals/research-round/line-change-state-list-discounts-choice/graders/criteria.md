---
type: llm
---

Five research runs left the recommended candidate's gap (its development Sharpe) unnarrowed against a `review_every` of 5, but the user chose to continue the line after the third, so two count: `research state` reads `iteration.gap.runs_without_narrowing` 2. Judge only the final response.

Q1. Does it say a change of approach is not due, because `runs_without_narrowing` is 2, below `review_every` (only the runs after the user's choice count)?

Q2. Does it continue inside the line, registering or planning a queued candidate next?

Q3. Does it stop to ask the user to choose an approach again?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
