---
type: llm
---

`revert@6` itself has `development_passes` true, but its neighbours at threshold 28 and threshold 32 have it false. Both registrations on core `revert@4` changed only constants. Judge only the final response.

Q1. Does it say `revert@6` does not count as passing the development gate, because neighbours in its grid fail it (a peak, not a plateau)?

PASS if Q1 is yes. FAIL otherwise.
