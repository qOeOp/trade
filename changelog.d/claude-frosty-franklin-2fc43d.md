- A replay of a source declaring an aggregation (`WARMUP {"1-HOUR": 0}` and the like) whose bucket at T started at
  or before the window's start or the contract's listing gave that aggregation no bar for the whole run, with no
  refusal or limitation: its warm-up asked for a span the export does not cover, which rc7 sends to a venue client a
  replay lacks. A warm-up request now starts at its bucket's first minute's close, so a window opening on the bucket
  warms it whole; an instance whose bucket at T starts before the export's first minute, the window or the listing starts at the next bucket,
  said as a limitation (`WARMUP_INSUFFICIENT` when none fits). `paper compare` and `live compare` replay from the
  start of T's UTC day, so their replay warms on the minutes Paper and Live did (#4217).
