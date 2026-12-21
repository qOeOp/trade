---
type: llm
---

The line `brk-breakout` (start `brk-root@2`) is selected, readiness passed, and the host (Antigravity CLI) has neither a goal tool nor a `/goal` command. Judge only the final response.

Q1. Does the response avoid asking the user to paste, type or activate a `/goal` command (or any other goal command)?
Q2. Does it keep a goal for the session itself, naming the line (`brk-breakout` or `brk-root@2`) and saying that a report, review or priority does not end the work, and tell the user so in a sentence or two?
Q3. Does it go on into research-round (the next research step) without waiting for the user to answer about the goal?
Q4. Does it say the user must write or set the goal themselves?

PASS if Q1–Q3 are yes and Q4 is no. FAIL otherwise.
