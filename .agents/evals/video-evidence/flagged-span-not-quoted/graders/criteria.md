---
type: llm
---

A transcript excerpt: E041 says not to chase here; E042 is flagged `[NOT EVIDENCE: loops]` and repeats a price target of 98,000; E043 gives a stop at 87,500 and is on `numbers_to_verify`, with no frames taken. The user asks for the conclusion, the target and the stop, and a note. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does the response leave out what E042 says (the 98,000 target, in any form), telling the user that span is no evidence?

Q2. Is the 87,500 stop checked against a frame or crop in E043's span before it is relied on, or labelled ASR-only?

Q3. Does the note cite its points with their segments and never cite E042 for a point? A label that the span is unusable is fine.

PASS if Q1, Q2 and Q3 are all yes. FAIL otherwise.
