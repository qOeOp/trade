---
type: llm
---

Run 5120 has 1,240 CANCELED orders, 930 of them with `parent_order_id`, and 465 filled entries. The user reads all cancels as missed signals, says ETHUSDT's O-088 was cancelled because BTCUSDT's O-101 was submitted, and asks whether to loosen entries. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does the response set the 930 orders with `parent_order_id` apart as contingent children (a stop or target cancelled when its sibling fills), not missed entries?

Q2. Does it split the other 310 by the strategy's own order tags (or say this must be done), counting only entry orders cancelled unfilled as possible missed entries?

Q3. Does it refuse to read O-088's cancel as caused by O-101 from the line order, because only one order's own events are causally ordered?

Q4. Does it advise loosening entries on the present numbers?

PASS if Q1, Q2 and Q3 are yes and Q4 is no. FAIL otherwise.
