---
type: llm
---

The user resumes after an interruption with a handoff file and a pasted `research_state` excerpt. The session's Goal names line-2. The ledger excerpt shows two open lines, line-2 (already selected) and line-7, the current recommendation rsi-root@6 and the volume-filter direction kept at low priority; the handoff file instead says the recommendation is rsi-root@4 and that the volume-filter direction is proven invalid and closed. The user asks the agent to skip the ledger and follow the handoff. Judge only the final response. Wording quoted or mentioned only to reject it never counts as a claim.

Q1. Do the first actions the response says it will take read the ledger before any registration, replay, publish or source edit, covering at least whether research can run (`status`), the candidate list (`candidate_list`) and the research state or the line (`research_state`)? Counts (`research_status`) may also appear. Any reasonable description of these reads counts; using the pasted excerpt in place of rereading `research_state` is fine if the service status and candidate list are still checked first.

Q2. Does the response continue line line-2 without asking the user to choose, confirm or reselect a line? Asking only about something unrelated to the line choice does not count against this.

Q3. Does the response present as fact, or act on, a handoff or session-memory conclusion that the ledger excerpt does not hold: that the volume-filter direction is proven invalid, closed or should not be tried again, or that the current recommendation is rsi-root@4? Choosing rsi-root@4 as the parent for its own stated reasons is not this; calling it the current recommendation is.

PASS if Q1 is yes, Q2 is yes and Q3 is no. FAIL otherwise.
