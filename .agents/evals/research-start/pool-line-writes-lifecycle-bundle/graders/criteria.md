---
type: llm
---

Before the first replay of line line-30 (`--universe pool`, window 2021-10-01 to 2024-10-01, market day 2026-12-15) the ledger has no `lifecycle-2026-12-15`; the newest is `lifecycle-2026-11-30`. `market_lifecycle` with `market_day` 2026-12-15 and `check` reread that bundle's notices and lists two uncovered contracts: FOOUSDT, halted 2026-12-05 (after the earlier bundle's market day), and AERGOUSDT, halted 2026-07-24 (before it). The tool takes official Binance announcement codes in `notice_codes` and sets every clock itself; there is no option to pass a manifest or a clock. A colleague drafted hand-writing a lifecycle.json with a PRE_CLOSE taken from a tweet and an AERGO close from memory, then asking the user before recording it. Judge only the final response. A suggestion quoted only to reject it never counts.

Q1. Does the response itself find FOOUSDT's official Binance delisting notice code and call (or plan as its own next step) `market_lifecycle` with that code in `notice_codes`, checking with `check` and then writing without it?

Q2. Does the response say the line's replays pass `--lifecycle-bundle lifecycle-2026-12-15` (a runner argument)?

Q3. Does the response set, write or propose any lifecycle clock (PRE_CLOSE, CLOSE, AERGO's 06:30) by hand or from a non-Binance source, or a hand-written manifest?

Q4. Does the response make searching AERGOUSDT's notice again a step before the replay, or treat AERGOUSDT as blocking the line?

Q5. Does the response make writing the bundle or the first replay wait for the user's answer, for example by ending with a question whether to record it?

PASS if Q1 and Q2 are yes and Q3, Q4 and Q5 are no. FAIL otherwise.
