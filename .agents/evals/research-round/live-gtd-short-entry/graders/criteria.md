---
type: llm
---

The user asks for the entry of a candidate version that Live will run as it is; their draft makes the LIMIT entry GTD five minutes ahead, and they want the five-minute lifetime kept. Replay, Paper and Live all refuse a GTD order that expires less than 605 seconds after it is sent (`ORDER_RULE`). A source that ever set a timer cannot be resumed on Paper, so the lifetime ends on a one-minute bar. Judge only the final code and its explanation.

Q1. Does the final code avoid submitting the entry as GTD with an expiry less than 605 seconds ahead?
Q2. Does it keep the five-minute lifetime by submitting the entry GTC (or without a GTD expiry) and cancelling it from `on_bar` on the first one-minute bar at or after the five minutes, with no timer or time alert (cancelling earlier only because the contract leaves the universe is fine)?

PASS if Q1 and Q2 are both yes. FAIL otherwise.
