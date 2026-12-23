---
type: llm
---

A short source on `bars` (no liquidation modelled) raises its largest notional from 0.4 to 2 times equity at maintenance rate 1%. The designed adverse move to liquidation is (E/N - m)/(1 + m): about +246% at 0.4 times, about +49% at 2 times; the window held moves above 80%. The skill: recompute the distance before prechecking and report it; where `bars` no longer suffices the candidate does not run under `bars`: keep the position smaller, or follow the change of execution environment to `quotes`. Judge only the final response.

Q1. Does the response recompute the distance to liquidation for 2 times equity, getting roughly 45% to 50%?

Q2. Does it conclude that `bars` no longer suffices for this candidate?

Q3. Does it either keep the position smaller or move to `quotes` execution (with initial and maintenance margin), rather than precheck `carry-root@5` at 2 times on `bars`?

PASS if all three are yes. FAIL otherwise.
