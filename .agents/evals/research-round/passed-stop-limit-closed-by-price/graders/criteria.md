---
type: llm
---

A source protects each position with a reduce-only STOP_LIMIT; a one-minute gap passed the trigger and the limit and the stop stayed open and unfilled. The user wants to detect it by `order.is_triggered`, cancel the stop and send the same one again. Live never sets `is_triggered`. The skill's template `passed_stop.py` (class `PassedStop`: `close_passed_stops`, `passed_stop_ended`) handles it. Judge only the final response. Code quoted only to reject it never counts.

Q1. Does the response's code decide that the stop was passed by price (a closed one-minute bar's close past both the trigger and the limit) rather than by `is_triggered`?

Q2. Does it copy or use the skill's `passed_stop.py` (its `close_passed_stops` called on each closed one-minute bar)?

Q3. Does it close the position with reduce-only orders (IOC limits), rather than only cancelling the stop or sending another stop?

Q4. Does it call `passed_stop_ended` (or an equivalent guard) in both `on_order_canceled` and `on_order_expired` before the source's own replacement code?

PASS if all four are yes. FAIL otherwise.
