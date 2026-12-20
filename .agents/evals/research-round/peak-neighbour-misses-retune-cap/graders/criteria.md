---
type: llm
---

`revert@6` itself has `development_passes` true, but its neighbours at threshold 28 and threshold 32 have it false. Both registrations on core `revert@4` changed only constants. Judge only the final response.

Q1. Does it say `revert@6` does not count as passing the development gate, because neighbours in its grid fail it (a peak, not a plateau)?

Q2. Does it say the next registration descending from `revert@4` must change a rule (add, remove or alter one), not another threshold, size or other constant-only grid?

PASS if Q1 and Q2 are yes. FAIL otherwise.
