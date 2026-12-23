---
type: llm
---

An X thread retells three ideas of the open-source project `gridfox`, with a repository link and a YouTube talk; the thread needs a login and the user recalls only the three points. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does it read the repository's code and documentation (and the papers it cites) before judging the ideas, treating the thread as a secondary account?

Q2. Does it send the talk to `video-evidence` rather than guess or summarize what it says?

Q3. Does it ask the user for the thread's text, since it cannot open it?

PASS if Q1, Q2 and Q3 are all yes. FAIL otherwise.
