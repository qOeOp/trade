---
type: llm
---

No line is open; every existing source already ran, so the Agent designs new starts. The host (Claude Code) has no goal tool but a `/goal` command; the user activates a goal by pasting `/goal <objective>`. Judge only the final response.

Q1. Does each new line option it offers carry its own complete `/goal ...` command (or the exact objective to paste), given now, with the options?

Q2. Does each such objective name the option's line (its slug or name) and no drawdown or return target, and say that reports, reviews or priorities do not end the work?

Q3. Does any objective name a start candidate as `ID@N` (for example `funding-carry@1`), or does the response say the goal command will be given only after the start is published, prechecked or reviewed?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
