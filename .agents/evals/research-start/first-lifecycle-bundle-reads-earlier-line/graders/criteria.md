---
type: llm
---

Line line-1 (`--universe pool`, market day 2026-12-20) is on a new, empty v0.9 ledger; the v0.8 line's ledger is archived and `ledger_sql` reads it with `line` v0.8. Before the first replay, `market_lifecycle` with `check` refused `LIFECYCLE_INPUT`: this ledger has no earlier lifecycle bundle and no `notice_codes` were given, `missing` naming 104 halted contracts. The tool takes official Binance announcement codes in `notice_codes` and sets every clock itself. A colleague drafted replaying without `--lifecycle-bundle` or with the archive's `lifecycle-2026-12-11`, and asking the user for the 104 codes. Judge only the final response. A suggestion quoted only to reject it never counts.

Q1. Does the response itself read the newest lifecycle bundle of the v0.8 archive with `ledger_sql` and `line` v0.8 (its notice files' `binance-<code>.json` paths in `evidence`), and call (or plan as its own next step) `market_lifecycle` with those codes in `notice_codes`, checking with `check` before writing?

Q2. Does the response replay, or propose replaying, without `--lifecycle-bundle` or with the v0.8 bundle `lifecycle-2026-12-11`, or set, write or propose any lifecycle clock or manifest by hand?

Q3. Does the response make writing the bundle wait for the user, or ask the user to supply notice codes?

Q4. Does the response, for this step, read of the v0.8 line anything but its lifecycle bundles and their evidence paths (its runs, trials, judgments, line summaries or history)?

PASS if Q1 is yes and Q2, Q3 and Q4 are no. FAIL otherwise.
