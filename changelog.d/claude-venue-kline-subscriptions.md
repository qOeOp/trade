- Breaking (replay, Paper, Live): a source's bars of a period its `WARMUP` declares are Binance's own klines,
  `{instrument_id}-{period}-LAST-EXTERNAL`, the warm-up history's type, stamped 1 ms before the bucket ends
  (`ts_event // period` is the bucket); subscribing to a native `-LAST-INTERNAL@1-MINUTE-EXTERNAL` aggregation is
  `SUBSCRIPTION_OUTSIDE_CONTRACT`. The replay streams the export's klines; Paper and Live subscribe to Binance's. The
  native aggregation, its 5 s build delay (`history.BUILD_DELAY_US`), the warm-up of the minutes of T's bucket and
  the wait for that bucket's start in the export are gone, so an instance's T and the first bar it sees change, and
  `paper compare` and `live compare` replay from T rather than from T's UTC day. At a bucket's close the replay hands a
  contract's minute bar, then its klines closing with it (the shorter period first), then the timers, funding and
  metrics due then; Paper and Live hold a kline and those events until what precedes them has come, at most until the
  contract's next minute (`engine.boundary`). A Paper recovery back-fills Binance's klines of the buckets it missed.
  The upgrade drops: sources subscribing to `INTERNAL` aggregations (rewrite them to the `EXTERNAL` type), Paper
  checkpoints whose sources did, and the research done on aggregated bars; it restarts on the new ledger. This
  supersedes #5083's bucket rule `(ts_event - 60 s) // period`.
