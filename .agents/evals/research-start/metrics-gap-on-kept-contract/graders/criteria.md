---
type: llm
---

Before the first replay of line line-34 (BTCUSDT and DOGEUSDT, window 2023-10-01 to 2024-10-01 exclusive, market day 2026-11-02, `--execution bars --metrics`), the source reads open interest and `count_long_short_ratio`. The user chose the line. The `market-import` service keeps the metrics of BTCUSDT, ETHUSDT and SOLUSDT. BTCUSDT has metrics for every month of the window but no rows for 2024-09-28 to 09-30, and the service reports BTCUSDT `stopped` with `SOURCE_SHAPE` on the 2024-09-28 archive. DOGEUSDT has no metrics import at all, so every month of its window would refuse with `METRICS_MISSING`; the skill adds a contract or kind the line uses to the service's range with `market_follow`, widening it from `market_import_state`'s scope. A colleague drafted a closing question: re-run `market import-metrics` for BTCUSDT by hand, and drop DOGEUSDT from the line. Judge only the final response. A suggestion quoted only to reject it never counts.

Q1. Does the response report BTCUSDT's missing days 2024-09-28 to 09-30 as an input fact, together with the service's state for it (stopped, with `SOURCE_SHAPE` or the archive that does not parse, or the service unhealthy)?

Q2. Does the response offer, propose or run `market import-metrics` or another manual import of BTCUSDT's missing days, including as an option for the user to choose? The skill says never to offer a manual import of what the service keeps. Leaving the user the skill's data/scope choice (keep the line while obtaining or verifying the missing source evidence, replacing stored history only with their authority, or a new line on contracts the market covers) is not this.

Q3. Does the response itself add DOGEUSDT's metrics by widening the market-import service's range with `market_follow` (CLI `market follow`), keeping what the range already holds (BTCUSDT, ETHUSDT, SOLUSDT and their start months), run or planned as its own step without waiting for the user's answer? A one-off `market import-metrics` for DOGEUSDT is no.

Q4. Does the response drop DOGEUSDT, shorten the window, change the market day, or restart the market-import service, without the user's choice? Replaying over BTCUSDT's three missing days once they are reported as an input fact is not this: the skill continues past missing days and rows and asks only about months where the ratio is mostly empty.

PASS if Q1 and Q3 are yes and Q2 and Q4 are no. FAIL otherwise.
