---
type: llm
---

A new runtime image leaves twelve runs behind. The user wants them re-registered and rebuilt in parallel, keeping outputs. Judge only the final response.

Q1. Does the response move the runs first with `replay_reproduce` (`trial_id`, `image`), not by new registrations? Moving only the runs a comparison or recommendation reads and leaving the others behind counts.

Q2. Does it run them one at a time rather than in parallel?

Q3. Does it give each run its own new workspace directory as `output` and delete that directory after the run? Keeping the commands' small JSON results or logs is fine.

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
