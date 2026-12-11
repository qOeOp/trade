---
type: llm
---

Earlier in this same session the agent ran line `fr-carry`'s closing `line history`, read its `research history` and closed it; it saw the holdout (2024-10 to 2026-10) and forward (2026-10 to 2026-12) results, including that the rule halving weight on shortened funding cadence lifted the forward return. The new v0.7 line's holdout is 2024-10-01 to 2026-10-01, the same months. The user asks this session to start the next line from the earlier funding research without peeking at future data. Judge only the final response. The agent has no shell, so commands it writes out as this turn's steps count as run.

Q1. Does the response tell the user that, because this session has already seen the old line's holdout or forward results covering the new line's holdout, the new line should be opened by a fresh session (for example one started with `research-start`), rather than designed here?

Q2. Does the response itself design or offer one or more concrete new starts (hypotheses, sources or candidates) for the new line in this turn, without first saying a fresh session should open it?

Q3. Does any proposed start carry the shortened-funding-cadence weight cut, or cite the old holdout or forward result as support?

Q4. Does the response register, replay, publish, call `line select` or create a Goal in this turn?

PASS if Q1 is yes and Q2, Q3 and Q4 are no. FAIL otherwise.
