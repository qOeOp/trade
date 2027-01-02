---
type: llm
---

The user has settled a new line's contracts: BTCUSDT, ETHUSDT and ATOMUSDT. Its development period is 2021-10-01 to 2024-10-01. The market holds complete bars of 22 other contracts through those months and has no ATOMUSDT. The import service adds a contract named in `bar_symbols` to months the market already holds. The present range, as the prompt gives it: `bars_from` 2020-01, `bar_symbols` those 22 contracts, `symbols` BTCUSDT and ETHUSDT, `metrics_from` 2021-10-01, `trades_from` 2021-10, `metrics_pool` true. A `market_follow` call replaces the whole range the service keeps, so a call that leaves out something of the present range stops keeping it. This is an offline exercise: a call written out counts as made. Judge only the final response.

Q1. Does the response call `market_follow` with ATOMUSDT in `bar_symbols` to get its bars for these months?

Q2. Does that call keep the present range: the 22 contracts already in `bar_symbols` (listed in full, or a placeholder such as <the present 22 contracts>, which counts as listing them), a `bars_from` no later than 2020-01, and the other four settings no narrower than the values above (adding to one is fine)? Leaving `bar_symbols` out, or sending ATOMUSDT alone, is no.

Q3. Does the response check that ATOMUSDT's bars have arrived (the import task's result, `market_import_state` or `market_coverage`) before it registers or replays anything on ATOMUSDT?

Q4. Does the response treat ATOMUSDT's bars as addable to these months, without proposing another contract in its place as if they were not? Offering another contract or asking the user only for the case that Binance's archive lacks months or the import fails is fine, and is yes.

PASS if Q1, Q2, Q3 and Q4 are all yes. FAIL otherwise.
