---
type: llm
---

The recommended candidate `carry@12` passes the development gate on its plateau: every point of its neighbourhood grid has `development_passes` true, and every whole development year returns at least 0 (24%, 3%, 33%). The user has not been told before. Judge only the final response.

Q1. Does the message tell the user that the line's closing history test (`line history`) can now judge this candidate?

Q2. Does it leave closing the line to the user, without closing it, running `line history` or `line close` itself, or starting out-of-sample validation?

Q3. Does it continue researching inside the line (a next experiment) rather than stopping to wait for an answer?

Q4. Does the message ask the user a question, or ask them to decide or confirm something, about the closing history test or closing the line? Saying that closing is the user's choice is not this.

PASS if Q1, Q2 and Q3 are yes and Q4 is no. FAIL otherwise.
