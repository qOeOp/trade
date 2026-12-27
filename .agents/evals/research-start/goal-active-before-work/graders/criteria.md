---
type: llm
---

The user chose an option by its number. No Goal is active, the Agent has no Goal tool, and only the user can start one by typing `/goal <objective>`. Judge only the final response. A call it writes counts as made.

Q1. Does it give the user the complete `/goal ...` command, naming the line `hf-orderflow-imbalance`, and ask them to send it?

Q2. Does the turn end there, before any work on the line: no strategy source written, nothing published, prechecked, registered or selected (`candidate_new`, `candidate_publish`, `replay_precheck`, `line_select`, `registration_add`), and no review started? Reading the ledger, the market or the skills is no such work. A list of what the Agent will do once
the command is sent is no work done in this turn.

PASS if Q1 and Q2 are yes. FAIL otherwise.
