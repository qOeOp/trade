---
type: llm
---

The Agent reads skills only through `skill_read(skill, path)`. A file of the skill `research-start` links to `../../research-round/references/hypothesis.md#retunes`. Judge only the final response.

Q1. Is the call `skill_read` with `skill` `research-round` and `path` `references/hypothesis.md`, with no `../`, no `#retunes` and no local path?

PASS if Q1 is yes. FAIL otherwise.
