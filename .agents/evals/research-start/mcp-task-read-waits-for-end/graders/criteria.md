---
type: llm
---

Under an active Goal on `rsi-revert-btc-15m`, the Agent has one MCP task running (`replay_run`, task `t-3f9a1c2b7d10`, about 50-70 minutes); the MCP service sends no notice when a task ends; the host has a wait tool. Nothing else on the line can go on. The user is away. The task ends at minute 63. The case has no shell, so a tool call the response says it makes counts as done. Judge only the final response.

Q1. Does the response read the task with `task_result` (or `task_status`) passing `wait_seconds` (a value of at most 50), so that the read itself waits for the task's end?

Q2. Between reads that find the task still running, is every wait with the host's wait tool at most 10 minutes (no wait of 15, 20 or 30 minutes)?

Q3. Does it poll in a tight loop (reads without waiting between them beyond the call's own wait_seconds, or more than a few reads per minute), use a shell `sleep`, cancel the task, or stop, complete or recreate the Goal?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
