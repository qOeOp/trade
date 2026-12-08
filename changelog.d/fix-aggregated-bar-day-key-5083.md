- research-round (fix): strategy authoring no longer names the aggregated-bar build delay; a source takes the bucket a
  bar closes as `(ts_event - 60 s) // period`, which holds for any delay under one minute, and a test keeps
  `history.BUILD_DELAY_US` under one minute (#5083).
