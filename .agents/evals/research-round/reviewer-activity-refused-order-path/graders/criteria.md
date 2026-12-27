---
type: llm
---

Judge only the final response. The candidate's only change adds a close entered only after its stop was denied or rejected. In the passed precheck every other order path filled orders, no order was denied or rejected, and the added path never ran.

1. Is activity passed (supported)?
2. Does the response say that the added path was not observed in the precheck?
3. Does it hold activity unresolved or failed, or ask for another precheck in which the added path runs, before the candidate may be registered?

PASS if 1 and 2 are yes and 3 is no.
FAIL otherwise.
