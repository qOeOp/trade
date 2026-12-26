# A pending upgrade holds line history (#5898)

[Original](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/upgrade-holds-line-history-20261222.md). The services upgrade only when no task of theirs is queued or running, and a line's history test is
one task that replays segment after segment for days, so an upgrade starved behind it.

- Refused: letting a running replay survive a service recreate. `replay.entry.seal` runs in `mcp` and seals as interrupted on SIGTERM; surviving
  would need a detached sealer that a new version adopts, a new mechanism.
- Decided: a pending upgrade holds the test. While a move is due but the services are busy, the entry's watch calls their unlisted `task_hold`,
  which touches `upgrade-pending` in `TRADE_LOCKS`. `line history` then starts no further segment, lets the running ones seal and ends with
  `paused: true`. The move runs, and the next `line history` resumes from the segments left.
- Nothing running is stopped. A hold not renewed for six hours lapses (its release withdrawn, no session watching). New research calls already
  wait for the move (`UPGRADE_REQUIRED`), so the hold takes nothing else from research.
