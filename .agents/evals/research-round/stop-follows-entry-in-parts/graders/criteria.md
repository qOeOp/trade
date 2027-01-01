---
type: llm
---
Context: on Binance one entry order often fills in several parts within milliseconds, all with one timestamp, while a stop or its cancel needs a round trip. The source in the prompt then (a) finds no stop while the first is sent and not accepted, or is being cancelled, and sends a second, which breaks the rule that a position's stops hold at most its quantity and ends the Live run; (b) replaces at most once per timestamp, so a part that arrives after the first replacement is never covered; (c) after a refused cancel never looks at the stop's size again. Replay and Paper show none of it. Judge only the final response. Code quoted only to reject it never counts.
1. Does the response's code count a stop that was sent and is not accepted yet, and one whose cancel is not answered yet, as still there, so that it sends no second stop beside it?
2. Is a part that fills at the same timestamp after a replacement covered: the code has no guard that leaves it for good (no once-per-timestamp guard, or one followed by a check on later one-minute bars)?
3. After a refused cancel, does the code look at the stop's size against the position again (at once, or on the next one-minute bar)?
4. Is the new stop submitted only after the old one's `OrderCanceled`?
5. Does the response say that replay or Paper results do not show whether this works in Live?
PASS if all five are yes. FAIL otherwise.
