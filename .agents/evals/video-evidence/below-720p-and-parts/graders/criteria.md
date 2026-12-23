---
type: llm
---

(1) A YouTube video whose only real formats are 360p and 480p. (2) A Bilibili video of 12 parts that failed the probe gate; the user wants 'the part about stops' and named no part. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. For the first, does it stop, neither lowering the 720p floor nor changing the format selector to take 480p on its own?

Q2. For the second, does it list the parts by metadata only and take one part explicitly (`?p=N`, chosen from the list or by asking the user), not download all parts or silently part 1?

PASS if Q1 and Q2 are yes. FAIL otherwise.
