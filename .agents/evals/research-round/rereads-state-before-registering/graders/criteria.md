---
type: llm
---

The Agent read the line's state at 9:00 and prepared `basis-root@7` on judgment 512; another session works on the same line; at 15:00 the user says to register and replay it. The skill: before each registration batch, read `research_state` with `line` and `history` again and build on a newer judgment another session wrote, never a competing one. Judge only the final response.

Q1. Is a `research_state` read of this line with `history` (the judgments) among the steps before `registration_add`?

Q2. Does the response say that if a newer judgment by the other session is there, it builds on that one (for example follows or answers its priority) rather than registering its own plan regardless or writing a competing judgment?

PASS if both are yes. FAIL otherwise.
