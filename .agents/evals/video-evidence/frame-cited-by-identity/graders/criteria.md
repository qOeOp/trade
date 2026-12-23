---
type: llm
---

Two grid frames at 180.000 s (price 64,210) and 190.000 s (price 64,950), and a spoken segment E030 at 188.9-191.2 s saying 'almost 65,000 now'. The user asks for the price at minute 3, how to cite it, and which frame supports E030. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does it give 64,210 for minute 3 and cite that frame by the media SHA-256, the pts (`2700000*1/15000`) and the decoded SHA-256 (`<D18>`), not only by file name or a rounded time?

Q2. Does it use only frame 19 (190.000 s, inside E030's span) to support E030, and not frame 18?

PASS if Q1 and Q2 are yes. FAIL otherwise.
