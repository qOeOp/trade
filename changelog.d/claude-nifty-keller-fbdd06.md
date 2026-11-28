- `engine.compare_reports` (paired acceptance and the cross-CPU runtime-image checks) also requires equal semantic
  fingerprints of `order_events`, `exposures` and `fill_volumes`, and refuses a report directory without them.
  Before, two replays differing only in those tables passed.
