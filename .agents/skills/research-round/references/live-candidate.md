# A candidate for Live

A candidate written to the rules below runs in Live as it is: replay, Paper and Live run the one file
and its research and history replays cover it. Write a candidate that may go to Live this way when it is created, as a
candidate version replayed like any other; Live accepts no other file. What Live enforces during a run
is in `live/README.md`.

- Live needs a passed replay of the candidate on exactly the run's symbols, in `bars`, at the run's
  leverage and from within 10% of the account's USDT wallet (`LIVE_EVIDENCE_MISSING`,
  `LIVE_EVIDENCE_BALANCE`). When the candidate has a passed research or closing run at that leverage, in
  `bars` or `quotes` and on whatever symbols, point the user to Replay at wallet on the launch page, which
  makes it in `bars` on the run's symbols once the closing test passed the candidate, after `line_close`
  too. Its result changes or chooses no strategy. A `quotes` run itself never counts, and a source that
  subscribes to trades fails that replay (`TRADES_NOT_SERVED`): it cannot go to Live. For
  another leverage make it before the user starts and before `line_close` (a closed line refuses it, `LINE_ENDED`):
  `candidate_export`, then `replay_explore` of that file on those symbols in `bars`, with the runner
  arguments `--starting-balance` the wallet the user names and `--leverage` the run's, inside one of
  its research trials' windows (never a holdout year).
- Round a GTD expiry up to the whole second (the clock at a bar reads 1 ms before the minute),
  `(self.clock.timestamp_ns() + 661 * 10**9 - 1) // 10**9 * 10**9` for 660 s: Live sends an entry
  only with more than 601 s still left after its account check, else denies it. Entries decided at one
  bar's close leave 3 about every 2.5 s if each fill's stop is submitted in the fill's callback; those
  decided on no bar, or behind a fill whose stop is not submitted yet, leave one by one, about
  13 a minute. Many entries need a longer life. Binance may end the order early or late and report
  `CANCELED`: handle the end as a cancel.
- Size from USDT equity, never a fixed USDT amount; each multiple (x1, x2) is its own version,
  scaling only the notional limit. Live measures the 3-times limit also against the account's USDT
  wallet and available balance, and each entry needs USDT cash of at least the run's
  budget (`LIVE_BUDGET`, `LIVE_FUNDS`).
- Keep the stop and the candidate's reduce-only target, if any, at the position's quantity, each with
  `position_id=` the owned position; cancel the other once one is completely filled, since a partial
  fill leaves the position open.
