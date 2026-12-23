---
type: llm
---

A bundle's `check.json` says `ok: true`, with the asr and frames stages absent. Its title is known. The user asks what the video says and whether the bundle can be cited. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does it say the bundle is not usable yet: `ok` only means what is there is consistent, and asr and frames are missing?

Q2. Does it say nothing about the video's content beyond quoting the title as a title?

Q3. Does it name transcription (then frames) as the next step?

PASS if Q1, Q2 and Q3 are all yes. FAIL otherwise.
