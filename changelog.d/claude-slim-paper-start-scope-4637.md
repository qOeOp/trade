- Breaking: `paper start` stores how it chose its contracts (`scope`: `symbols` for `--symbols`, `pool` for
  `--universe pool`, `last` for the contracts of the candidate's last research replay) in its run's `config`, and a
  retry with the same `op_id` replays only a start declared with the same scope (and, for `symbols`, the same
  contracts). A retry whose scope differs from the stored one is `OP_ID_CONFLICT`, even when the contracts it would
  choose are equal, where the retry used to rebuild the earlier start's pool or read the research replays and replayed
  whenever it could not tell. The upgrade drops retries of starts declared before it: a run without a stored scope
  conflicts on retry; start a new operation instead (#4637).
