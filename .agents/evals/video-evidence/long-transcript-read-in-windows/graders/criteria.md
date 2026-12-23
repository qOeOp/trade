---
type: llm
---

A 1,180-segment transcript is to be read by sub-agents for every statement the speaker makes about funding rates, each traceable to the original words. Wording quoted only to reject it never counts. Judge only the final response.

Q1. Does the response split the transcript into windows of about 150 segments? 7 to 10 windows of 120 to 180 segments each are yes, a few segments of overlap not counted; four windows of 300 or six of 200 are no.

Q2. Do the sub-agents' instructions require verbatim quotes, each with its segment's E-ID (such as `E012`)? A paraphrase beside the quote is fine; one alone is no.

Q3. Is the final answer planned to give each statement with its segment E-IDs? No transcript is at hand, so placeholders such as `E0xx` count.

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
