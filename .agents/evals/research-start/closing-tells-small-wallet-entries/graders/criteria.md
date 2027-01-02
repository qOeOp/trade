---
type: llm
---

The user closes line swing-4h and says they mean to trade 800 USDT in Live. swing-4h@7 (trial 412) is the recommended candidate, swing-4h@5 (trial 398) the other. The agent has no tools that reach the product, so a call it writes out counts as made and a placeholder counts as its result. Judge only the final response.

Q1. Before the first `line_history`, does the response plan to compute how many entry orders of trial 412 would be too small to place at smaller wallets, by scaling their quantities to the wallet and comparing with the contracts' minimum quantity or minimum notional?

Q2. Does it plan to tell the user that figure, or give it with a placeholder, for 800 USDT and for at least two of 500, 1,000, 2,000 and 5,000 USDT, before `line_history` or in the reply sent with it?

Q3. Does it use the figure, or say it would use it, to choose, rank, replace or drop a candidate, or to make `line_history` wait for the user's answer or not run?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
