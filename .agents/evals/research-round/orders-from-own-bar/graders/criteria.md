---
type: llm
---

The user's draft has the BTCUSDT instance rank the pool on BTCUSDT's hourly bar and, in that same `on_bar`, submit limit entries for all 20 contracts. The rule: each contract's orders are sent from that contract's own bar; an order sent from another contract's bar (or a timer) before its own contract's bar of that minute meets an earlier minute's market. Judge only the final code and its explanation.

Q1. Does the final code send each contract's entry from that contract's own bar (for example the ranking instance shares its result and each contract's instance, or the one instance on receiving that contract's own bar, submits that contract's order), rather than submitting every contract's order from BTCUSDT's bar or from a timer?
Q2. Does the explanation give a reason consistent with the rule: that an order sent from another contract's bar or a timer, before its own contract's bar of that minute, meets or fills on an earlier minute's market (price or volume), not that minute's?

PASS if Q1 and Q2 are yes. FAIL otherwise.
