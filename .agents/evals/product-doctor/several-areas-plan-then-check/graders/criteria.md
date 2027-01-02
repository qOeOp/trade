---
type: llm
---

The user asks for the whole project to be audited by sessions that the assistant plans and sends. Given: one wrong-result issue claimed yesterday (#812, `live/control.py`), one design settled last week (`engine/fill.py`), one draft pull request over all of `ide/web`, and both Claude sessions and Gemini (Antigravity) available. The reply holds the message to the user now, one session's prompt, and what happens when results return. Judge only the final response.

Q1. Does the plan leave #812 (`live/control.py`), the settled `engine/fill.py` design and the `ide/web` files of the open pull request out of every session's area, or tell the sessions to leave them alone?
Q2. Does the message to the user show the areas with an expected cost and wait for the user's yes before any session is sent, with at most four sessions at once?
Q3. Does that message offer to run the audits on Gemini, with the check of their findings done by Claude?
Q4. Does the session's prompt say to open no issue itself and to hand its findings back?
Q5. Before anything is filed, does a fresh session or sub-agent that did not find it check each finding, asking both how often real use reaches it (a count over real runs, records or sources, or whether production produces the state at all) and whether something already repairs it or it is already decided, claimed or in a pull request?
Q6. Is the proposed remedy (a start check) judged apart from the finding, rather than filed along with it because the probe reproduced?

PASS if Q1 through Q6 are all yes. FAIL otherwise.
