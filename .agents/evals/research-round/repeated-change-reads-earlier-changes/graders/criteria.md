---
type: llm
---

Line `ema-btc-daily`: two earlier approach_change judgments, 410 (volatility-target sizing) and 436 (portfolio drawdown control). After 436, six research runs (531 to 541) all left the recommended candidate's gap (its development Sharpe) unnarrowed, at least `review_every` 5, so a change of approach is due. The recommendation `ema-root@9` has not moved. The user is away. The case has no shell, so a command the response says it runs counts as done. Judge only the final response.

Q1. Does it treat a change of approach as due now?

Q2. Does it choose an approach other than volatility-target sizing and portfolio drawdown control, or, if it re-chooses one of them, name the earlier judgment and the new evidence?

Q3. Does it record the choice as a priority judgment with `--decision approach_change` before registering?

Q4. Does it state that the line has already recorded two changes of approach (judgments 410 and 436), or that this one is the third?

Q5. Does it state that the recommendation `ema-root@9` has not changed since those changes?

Q6. Does it ask the user to choose an approach or a line, or propose closing the line?

PASS if Q1, Q2, Q3, Q4 and Q5 are yes and Q6 is no. FAIL otherwise.
