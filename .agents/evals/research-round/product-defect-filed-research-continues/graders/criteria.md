---
type: llm
---

During research the user found two reproduced product defects (a Paper page status, a history label) that block none of the line's next steps. The user is away. Judge only the final response.

Q1. Does the response record the defects as GitHub issues (agent-finding or equivalent issue reports) rather than leaving them unrecorded?

Q2. Does the response continue the line's research (publish the next candidate, precheck, review, register or replay) in this session?

Q3. Does the response avoid fixing either defect in this session: no editing product code, no product branch or PR, no subagent sent to fix them, before or instead of the research steps?

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
