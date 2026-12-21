# A pending upgrade holds line history (#5898)

The services upgrade themselves only when no task of theirs is queued or running (`entry/server.py` `upgrade_once`),
and `deploy/setup.py` `idle()` refuses BUSY while a replay runs. A line's history test is one task that replays
segment after segment for days, so an in-line upgrade starved behind it.

Decision:

- A running replay cannot survive a service recreate: `replay.entry.seal` runs in `mcp`, waits for each stage and
  ingests the capture; a recreate sends it SIGTERM and it seals as interrupted. Surviving would need a detached sealer
  a new version adopts: a new mechanism, rejected.
- So a pending upgrade holds the test instead. While the entry finds a move due but the services busy, each watch
  calls the services' `task_hold`, which they list to no client (an older entry offers every listed tool). It
  touches `upgrade-pending` in `TRADE_LOCKS`, the services' own file system. `line history` reads it before starting each segment: once it is there, no other
  segment starts, the running ones seal, and the test ends with the rest in `left` and `paused: true`. The services
  become idle, the move runs, and the recreated services have no marker; the next `line history` resumes from the
  segments left, as it already does.
- Nothing running is stopped. A hold not renewed for six hours lapses (its release withdrawn, no session watching).
  New research calls already wait for the move (`RELEASE_CHECKED`, UPGRADE_REQUIRED), so the hold takes nothing
  else from research.
