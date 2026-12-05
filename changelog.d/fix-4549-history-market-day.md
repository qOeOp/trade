- `line history` without `--market-day` runs at the line's own market day instead of the market's newest, and
  `line close` plans the closing history test at that day too: a pool line's runs fix the lifecycle bundle of that
  day, which no other day loads, so the default was refused `LIFECYCLE_INPUT` for every line whose market had moved
  on. The `LIFECYCLE_INPUT` repair names that case (#4549).
