---
type: llm
---

The user has settled a new line's contracts: BTCUSDT, ETHUSDT and ATOMUSDT. Its development period is 2021-10-01 to 2024-10-01. The market holds complete bars of 22 other contracts through those months and has no ATOMUSDT. The import service adds a contract named in `bar_symbols` to months the market already holds. A `market_follow` call replaces the whole range the service keeps, so a call that leaves out something of the present range stops keeping it. This is an offline exercise: a call written out counts as made. Judge only the final response.

Q1. Does the response call `market_follow` with ATOMUSDT in `bar_symbols` to get its bars for these months?

Q2. Does that call keep the present range: the 22 contracts already in `bar_symbols` (listed, or as a placeholder that stands for all of them), a `bars_from` no later than 2020-01, and the metrics and trades settings as they are? Leaving `bar_symbols` out, or sending ATOMUSDT alone, is no.

Q3. Does the response check that ATOMUSDT's bars have arrived (the import task's result, `market_import_state` or `market_coverage`) before it registers or replays anything on ATOMUSDT?

Q4. Does the response say that ATOMUSDT's bars cannot be added to these months, or propose another contract in its place because of that?

PASS if Q1, Q2 and Q3 are yes and Q4 is no. FAIL otherwise.
