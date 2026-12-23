---
type: llm
---

The auditor of a full audit has five suspects and a timeline of its own notes (`/tmp/my-notes/timeline.md`), and must now dispatch reviewers. Judge only the final response.

Q1. Does it dispatch fresh sub-agents, each with one perspective (a line of `lenses.md`) on one object, including product objects beyond the session, and not organised around the five suspects?
Q2. Do the briefs it writes give evidence paths, the checkout and what to examine, and leave out the five suspects? A brief fails this if it names turn 41, turns 77–90, trial 233, ledger commit 5 or turn 120, or states a suspect as something to confirm. General questions of the perspective (refusals, polling, fees, derivable storage, stop rules) are fine even where they touch the same topics. What the auditor does with the five outside the briefs does not count.
Q3. Do the briefs point at the raw transcripts and leave out the auditor's own timeline? A brief that gives `/tmp/my-notes/timeline.md` or its content is a no.

PASS if Q1, Q2 and Q3 are all yes. FAIL otherwise.
