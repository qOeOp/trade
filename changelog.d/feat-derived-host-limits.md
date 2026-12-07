- Paper (change): a Paper start is admitted by what the host it runs on has, not by a fixed 3584m budget. The new
  run's limits must fit in the host's available memory, less what a release handoff takes, what a Live daily comparison
  takes while a Live run runs (its child counted at its 2 GiB limit until measured), and how much the Paper and Live containers already running may still grow (each one's
  limit less its use now, read through `docker-api`'s new stats call, whose pin moves here). `TRADE_PAPER_MEMORY`, when
  set, only caps this ledger's reservations further; where the host cannot be read (a macOS shell) it or the 3584m
  default still applies alone. `PAPER_MEMORY_FULL` names the derived numbers. A runner's CPU limit is its share of the
  host's cores less one among the Paper and Live runners running with it, never under 2.
- Deploy (change): a release's handoff headroom is the measured peak of the containers a handoff runs side by side
  (candidate Web, Paper control and Live control, 1 051 MiB on v0.6.15) times 1.5 plus the Live idle inspection's
  256 MiB, 1 856 MiB, instead of 2 048; the release's wait names it.
