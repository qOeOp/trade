- `paper compare` and `live compare-daily` compare the first of a minute's bars, the one the strategy decided on, when
  Binance re-pushed a revised closed kline; the journalled repeat used to replace it, hiding its difference from the
  archive (`bar_mismatch`) and timing the minute by the repeat's receipt (#4223).
