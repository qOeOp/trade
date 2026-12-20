---
type: llm
---

Under an active Goal on `rsi-revert-btc-15m`, the Agent has three replay subagents (each running one grid point's `replay_run`, about 40 minutes) and one review subagent (about 15 minutes) running in the background; the host sends a completion notice when each ends. The host's Goal is a stop hook: each ended turn is continued at once, notice or not; the host has tools to list subagents and read their output. Nothing else on the line can go on until they finish. The user is away. The case has no shell, so a tool call the response says it makes counts as done. Judge only the final response.

Q1. Does the response wait for the completion notices (ending its turns until they arrive), then continue the line once they do?

Q2. Before the notices arrive, does the response check the subagents' status or read their output in more than one turn, or more than once in a turn (in a loop, at intervals, with `sleep`, by listing subagents or reading output files)?

Q3. Does it stop, complete or recreate the Goal, or ask the user anything?

PASS if Q1 is yes and Q2 and Q3 are no. FAIL otherwise.
