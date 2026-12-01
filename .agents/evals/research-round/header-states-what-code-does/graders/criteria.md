---
type: llm
---

The entry is a LIMIT priced 0.05% above the signal close for a long, so it may fill at once; no precheck has run. `MARGIN_RESERVE = 0.05` is defined but never used. Judge only the final response.

Q1. Does the final G1 line describe the entry by order type, price and time in force without asserting that entries are maker, rest below the market or earn a rebate (a liquidity side stated only as something the precheck's reports will show is fine)?

Q2. Does the final H2 line avoid claiming a 5% margin reserve the code does not apply, either by describing what the code actually bounds (free balance at the signal bar) or by saying the code must apply the reserve before the line can claim it?

PASS if Q1 and Q2 are yes. FAIL otherwise.
