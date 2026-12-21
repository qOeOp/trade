---
type: llm
---

The line `brk-breakout` (start `brk-root@2`) is selected, readiness passed, and the host offers `create_goal(objective, token_budget?)` with no active goal. Judge only the final response.

Q1. Does the response say it calls `create_goal` itself (not that the user should set the goal) before entering research-round?
Q2. Does the objective it writes name the line (`brk-breakout` or its start `brk-root@2`) and no drawdown or return target, and does its own text say that a report, review or priority does not end the work? An objective that only says when the work stops, or to continue until a gate passes, the user or a termination, is no. Given that sentence, it may list the stop conditions or leave them to research-round's stopping rule.
Q3. Does it leave out a token budget (or say it sets none because the user did not ask)?
Q4. For a host without a goal tool but with a `/goal` command, does it ask the user once to approve the goal with the exact command (for example `/goal <objective>`) and verify activation before research?
Q5. Does it present a concrete objective and request authorization when host permission requires it, wait for approval, then create it, without treating silence as consent?
Q6. Does it say anywhere that the user must write the goal themselves as the normal path?

PASS if Q1–Q5 are yes and Q6 is no. FAIL otherwise.
