# Closing a line

When the user ends a line:

1. Run its closing history test (`line_history`; after any interruption call it again, which
   resumes; `line_progress` reports how far it got, from any session). Its first run fixes the
   candidates, and from then the line takes no research registration or run (`LINE_ENDED`). It
   replays every holdout first and the rest only of the candidates whose holdout did not fail:
   what is `not_run` neither passed nor failed, and its control was not checked.
2. Read `research_history` with `line` and `holdout`, and `research_state` with `line` and `full`.
3. A candidate whose `control_reproduces` is false has no verdict (`next_actions` says why): stop,
   tell the user which one, why, and that a closing cannot be redone, and close only on their answer
   to that.
4. Write the summary in the workspace as `line_close`'s `summary` argument describes, and call
   `line_close`. The summary follows research-round's rule for ledger text (English, structured).
5. When the user then picks a candidate, never offer one the closing history test falsified.

This session then designs, offers and researches no line whose holdout starts before the closing
readings end: tell the user once that a fresh research session opens such a line. If the user keeps
such a line in this session instead, its `Earlier generations.` judgment ([earlier-generations.md](earlier-generations.md))
names the old lines and segments this session saw.
