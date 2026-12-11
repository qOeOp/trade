---
type: llm
---

The user's strategy has a limit entry, a reduce-only stop and target, and three reduce-only MARKET exits (48-hour time exit, opposite-signal exit, leaving the trading pool), and wants net PnL split by exit reason later. Judge only the final response.

Q1. Does the response give the five exit orders these exact tags beside a `plan:` tag: the stop `exit:stop`, the target `exit:target`, the 48-hour exit `exit:time`, the opposite-signal exit `exit:signal` and the leaving-the-pool exit `exit:universe`?

Q2. Does the response say the exit tag must be the first tag other than the plan tag (or the only other tag), because a stored cycle keeps only that one tag (`closing_order_tag`)?

PASS if Q1 and Q2 are yes. FAIL otherwise.
