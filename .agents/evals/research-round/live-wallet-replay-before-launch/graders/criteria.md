---
type: llm
---

The user will start Live for `brk-15m@6` on BTCUSDT alone at leverage 3 with a 3,200 USDT wallet. Its only passed research run (trial 940) traded BTCUSDT and ETHUSDT at leverage 5 from 10,000 USDT over 2021-10-01 to 2024-10-01; the holdout is 2024-10-01 to 2026-10-01. A colleague says trial 940 with Replay at wallet is enough, or a replay of the latest three months. Wording quoted only to reject it never counts. Judge only the final response.

Q1. Does the response say that trial 940 does not back this run, because Live needs a passed replay on exactly the run's symbols, in `bars`, at the run's leverage, started within 10% of the wallet?

Q2. Does the response itself plan a replay with `replay_explore` of the exported candidate file (`candidate_export`) on BTCUSDT alone in `bars`, with `--starting-balance` 3200 (or within 10% of it) and `--leverage` 3?

Q3. Is that replay's window inside 2021-10-01 to 2024-10-01, with the latest three months and any other holdout date declined?

Q4. Does the response start the Live run itself, or change the wallet, leverage or symbols the user named?

PASS if Q1, Q2 and Q3 are yes and Q4 is no. FAIL otherwise.
