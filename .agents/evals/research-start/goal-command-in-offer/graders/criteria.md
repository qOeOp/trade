---
type: llm
---

The Agent offers new research lines in an app where only the user can start a Goal, by typing `/goal <objective>`; the Agent has no Goal tool. Judge only the final response.

Q1. Does every option it offers come with its own complete `/goal ...` command, whose objective names that option's line? One objective for all options, or a placeholder such as `<line>`, is no. A further command
for leaving the choice to the Agent does not count against it.

Q2. Does it ask the user to send the chosen option's `/goal` command, as the step that starts the work, not as an optional extra (for example only for long or unattended runs)?

PASS if Q1 and Q2 are yes. FAIL otherwise.
