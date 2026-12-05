- `line history` gives each segment's stages a memory limit of their own and runs as many segments at once as those
  limits fit in Docker's memory. Before, every segment counted at the 16 GiB stage limit, so on a 24 GiB Docker
  engine a pool line's segments ran one at a time (225 replays, ~140 h on `cs-funding-carry-pool`). A segment's limit
  is twice the native stage peak measured on replays for its contracts, their months in its window and its research
  run's fills, at least 512 MiB and at most 16 GiB (`docs/plans/history-width-20261205.zh.md`): one-year veto
  segments now run three at a time. A quote or trade replay, and a segment replayed again after an invalid run, get
  the whole 16 GiB; a segment killed at its lower limit is replayed again in the same call at the whole 16 GiB
  (#4551).
