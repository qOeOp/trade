- The replay image no longer holds Paper's and Live's Binance warm-up reads: the pre-read, prime, fetch and funding
  settlements move from `engine/history.py` to `engine/warmup_read.py`, outside the replay closure, and the reads'
  thread pool into `engine.history`, so `engine/klines.py`, `engine/rest_pace.py` and `engine/binance_ban.py` leave
  the replay image and a fix to them no longer rebuilds it or moves research's runtime identity (#4581).
