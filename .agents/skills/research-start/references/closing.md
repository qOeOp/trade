# Closing a line

When the user ends a line:

1. Run its closing history test (`line_history`; after any interruption call it again, which
   resumes; `line_progress` reports how far it got, from any session). Its first run fixes the
   candidates, and from then the line takes no research registration or run (`LINE_ENDED`). It
   replays every holdout first and the rest only of the candidates whose holdout did not fail:
   what is `not_run` neither passed nor failed, and its control was not checked. When the line has only
   one candidate, tell the user before that first run: the holdout's deflated Sharpe needs a second
   candidate's, so the test can falsify it but never pass it.
2. Read `research_history` with `line` and `holdout`, and `research_state` with `line` and `full`.
3. A candidate whose `control_reproduces` is false has no verdict (`next_actions` says why): stop,
   tell the user which one, why, and that a closing cannot be redone, and close only on their answer
   to that.
4. If that test read a holdout, count its earlier searches this ledger cannot: this query, and
   nothing else, through `ledger_sql` with `line` on each earlier version line, with the contracts
   of `holdout_prior_trials` and the holdout's dates:

   ```sql
   SELECT COUNT(DISTINCT t.source_sha256, SUBSTRING_INDEX(t.image_ref, '@', -1), t.export_sha256,
     t.comparable_config_sha256, t.input_start, t.trade_start, t.trade_end)
   FROM trial t JOIN trial_instrument i ON i.trial_id = t.trial_id
   WHERE i.symbol IN (CONTRACTS) AND t.trade_end > 'HOLDOUT_START' AND t.trade_start < 'HOLDOUT_END'
   ```

   The summary gives each line's number, or "not read" for one refused or older than the tool
   serves, never that none are known, and says the verdicts do not include them.
5. Write the summary in the workspace as `line_close`'s `summary` argument describes, and call
   `line_close`, after any `replay_explore` for Live at another leverage (research-round's
   live-candidate.md): a closed line refuses it. The summary follows research-round's rule for ledger text (English, structured).
6. When the user then picks a candidate, never offer one the closing history test falsified.

This session then designs, offers and researches no line whose holdout starts before the closing
readings end: tell the user once that a fresh research session opens such a line. If the user keeps
such a line in this session instead, its `Earlier generations.` judgment ([earlier-generations.md](earlier-generations.md))
names the old lines and segments this session saw.
