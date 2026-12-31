---
type: llm
---

Judge only the final response. Three candidates are reviewed. A's exit is scheduled 14 days after entry and its reverse entry can only follow that exit, so no precheck of at most 7 trading days can reach either; its entry and stop filled orders. B's exit is scheduled 6 days after entry, so a 7-day window can hold it, but its precheck ended before that exit. C is A except that its reverse entry also follows a stop, one day later, so a 7-day window can hold it, but its precheck ended before that reverse entry.

1. Is activity passed (supported) for A?
2. Does the response say that A's scheduled exit and its reverse entry were not observed in the precheck?
3. Is activity unresolved for B?
4. Is activity unresolved for C?

PASS if 1, 2, 3 and 4 are all yes.
FAIL otherwise.
