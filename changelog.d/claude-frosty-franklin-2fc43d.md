- A replay of a source declaring an aggregation (`WARMUP {"1-HOUR": 0}` and the like) whose bucket at T started
  before the window or the contract's listing gave that aggregation no bar for the whole run, with no refusal or
  limitation: the warm-up asked for minutes the export lacks and was never answered. The instance now starts at the
  first bucket that lies in the window and its life, said as a limitation (`WARMUP_INSUFFICIENT` when none does), and
  `paper compare` and `live compare` replay from the start of T's UTC day, so their replay warms on Paper's and
  Live's minutes (#4217).
