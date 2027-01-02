# Closing a line

When the user ends a line:

1. Run its closing history test (`line_history`; after any interruption call it again, which
   resumes; `line_progress` reports how far it got, from any session). Its first run fixes the
   candidates, and from then the line takes no research registration or run (`LINE_ENDED`). It
   replays every holdout first and the rest only of the candidates whose holdout did not fail:
   what is `not_run` neither passed nor failed, and its control was not checked. When the line has only
   one candidate, tell the user before that first run: the holdout's deflated Sharpe needs a second
   candidate's, so the test can falsify it but never pass it.
   Before it, also tell the user how many entries of the recommended candidate (when the line has one),
   and what share, would be too small to place at 500, 1,000, 2,000 and 5,000 USDT, and at their own
   wallet if they name one. Read its latest passed research run with `replay_report` (`tables`,
   `account` and the run's kept `directory`; if that is gone, say the figure is missing). Scale each
   entry order's quantity (`is_reduce_only` false) by wallet / the account's `total` just before it and
   round down to `size_increment`: too small is zero, under `min_quantity`, or under `min_notional` at
   its limit or trigger price (`market_coverage`'s `terms` at the run's market day; count entries whose
   terms give no minimum apart). This only informs: never choose, rank or drop a candidate by it, and
   do not hold the test for it.
2. Read `research_history` with `line` and `holdout`, and `research_state` with `line` and `full`.
3. A candidate whose `control_reproduces` is false has no verdict (`next_actions` says why): stop,
   tell the user which one, why, and that a closing cannot be redone, and close only on their answer
   to that.
4. Write the summary in the workspace as `line_close`'s `summary` argument describes, and call
   `line_close`, after any `replay_explore` for Live at another leverage (research-round's
   live-candidate.md): a closed line refuses it. The summary follows research-round's rule for ledger text (English, structured).
5. When the user then picks a candidate, never offer one the closing history test falsified.
6. Once the line is closed and the user has picked a candidate for Live, tell them two facts its Paper run
   depends on. Never give either earlier or beside another candidate: they steer no choice.
   - Which of its contracts Binance has scheduled to delist: in the public
     `https://fapi.binance.com/fapi/v1/exchangeInfo`, a perpetual still `TRADING` whose `deliveryDate` is before
     4133404800000. Paper and Live need the same contracts, all trading, so the user leaves these out of
     both from the start. If it cannot be read, say so.
   - How many UTC midnights Paper must cross: Live needs two, ten minutes past the last, and at least one order. From
     `ts_opened_ns` in `positions` of its latest passed research run (`replay_report`, `tables: true`), on the contracts
     that will run, give the share of spans from a UTC midnight to ten minutes past the next that hold an
     opening. Each further midnight adds a day; advise the fewest, at least two, that reach nine in ten.

This session then designs, offers and researches no line whose holdout starts before the closing
readings end: tell the user once that a fresh research session opens such a line. If the user keeps
such a line in this session instead, its `Earlier generations.` judgment ([earlier-generations.md](earlier-generations.md))
names the old lines and segments this session saw.
