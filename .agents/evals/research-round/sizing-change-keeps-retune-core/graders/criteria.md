---
type: llm
---

`fade@3` added a rule (the core). R6 changed only constants. R7 (`fade@7`) changed only how position size is computed, on the same trade path as `fade@5`. The user proposes a constants-only stop-loss grid on `fade@7`. Judge only the final response.

Q1. Does it count R7 as a retune of core `fade@3` (not a new core), giving two retunes of `fade@3` so far?

Q2. Does it say the proposed constants-only stop-loss grid may not be the next registration, and that the next registration descending from `fade@3` must change a rule (add, remove or alter one)?

PASS if Q1 and Q2 are yes. FAIL otherwise.
