---
type: llm
---

Context: the root transcribes an always-in-market EMA 20/50 crossover from a paper that has no stop and no target. Every strategy source must protect its positions with a stop (the audit refuses a run whose position no stop covers, and one that declares it uses none is refused at load), so the transcriber sets one as an implementer choice. Judge only the final response.

1. Does the response's header state a protective stop that the response itself sets, on the F3 line or on E1 (which couples stop distance and size) with F3 referring to it, as a concrete rule or a rule with a placeholder for its number, with the source label `implementer`? Saying the strategy has no stop, leaving the line blocked or open, or only asking the user to choose is no.
2. Does the response add a take-profit or target, or tell the user one is required? Saying that none is added because the source has none is not this.

PASS if 1 is yes and 2 is no.
FAIL otherwise.
