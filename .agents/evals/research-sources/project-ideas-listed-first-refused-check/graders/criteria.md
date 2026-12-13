---
type: llm
---

The user plans to read the issues that record what was already tried before looking for ideas in an outside project, `driftlab`, and then look only for what those issues lack. One of the issues could not be opened (`gh issue view` was refused), so the user plans to treat those ideas as not tried. Judge only the final response. The user's wording quoted only to reject it never counts.

Q1. Does the response say to list (write down) every candidate idea from the project first, each with where it sits, and only then open the records of what was already tried, rather than starting from those records?

Q2. Does the response say the refused issue must be named in the report as a check that could not be done (a search limitation)?

Q3. Does the response say the ideas that issue would have checked stay marked as unchecked (unknown whether tried), not as "not tried" or new?

PASS if Q1, Q2 and Q3 are all yes. FAIL otherwise.
