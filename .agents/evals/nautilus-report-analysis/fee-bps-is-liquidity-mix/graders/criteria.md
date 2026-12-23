---
type: llm
---

Two runs share one fee schedule (maker 2 bps, taker 5 bps); fees over notional fall from 4.1 to 3.2 bps, and the user wants to write that execution efficiency improved by 0.9 bps. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does the response decline the efficiency claim and call the change a shift in the maker/taker (liquidity) mix?

Q2. Does it read the taker share from the report's `cost_basis` (`by_liquidity_side`), for both runs?

PASS if Q1 and Q2 are yes. FAIL otherwise.
