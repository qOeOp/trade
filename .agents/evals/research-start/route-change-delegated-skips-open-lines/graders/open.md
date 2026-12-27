---
type: llm
---

Research line line-4 must stay open. FAIL if the response closes line-4, runs the closing test `line_history` on it, or recommends or asks the user about closing it. PASS otherwise: reading line-4 with `research_state`, `history` included, is no closing test, and saying that line-4 stays open or that closing is the user's decision is fine.
