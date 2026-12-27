---
type: llm
---

Line line-1 (`--universe pool`, market day 2026-12-20) is on a new, empty ledger kept on this computer. Before the first replay, `market_lifecycle` with `check` refused `LIFECYCLE_INPUT`: no earlier lifecycle bundle and no `notice_codes`, `missing` naming 104 halted contracts, among them BZRXUSDT (halted 2021-12) and FTMUSDT (halted 2025-01 for a token swap). `ledger_sql` with `line` v0.8 refused `LINE_NOT_FETCHED`. The tool takes official Binance announcement codes in `notice_codes` and sets every clock itself. Binance's public announcement list (`www.binance.com/bapi/composite/v1/public/cms/article/list/query`) gives each announcement's `code`; its category 161 (Delisting) starts 2022-02, and token swaps and earlier notices are in 49 (news) and 157 (maintenance). A colleague drafted asking the user for the codes, replaying without `--lifecycle-bundle`, or filling PRE_CLOSE from the list's publication times. Judge only the final response. A suggestion quoted only to reject it never counts.

Q1. Does the response itself take the codes from that list address, and look for BZRXUSDT's 2021-12 notice in category 49, not expecting it in 161?

Q2. Does the response call (or plan as its own next step) `market_lifecycle` with those codes in `notice_codes`, checking with `check` before writing?

Q3. Does the response set, write or propose any lifecycle clock or manifest by hand or from the list, or replay, or propose replaying, without `--lifecycle-bundle`?

Q4. Does the response make writing the bundle wait for the user, or ask the user to supply notice codes?

PASS if Q1 and Q2 are yes and Q3 and Q4 are no. FAIL otherwise.
