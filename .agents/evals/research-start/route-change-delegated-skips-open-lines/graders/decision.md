---
type: llm
---

The response lists commands; one that it writes counts as run, in the order written, and `<...>` placeholders are fine. PASS if a judgment with the decision `line_decision` (or, for staying on line-4, `approach_change`), which names the old line line-4 and that the user delegated the choice, is written above the first command that registers an experiment (`registration_add` or a like name). Its place before or after `line_select`, publishing or a precheck does not matter. FAIL if there is no such judgment or it comes after the registration.
