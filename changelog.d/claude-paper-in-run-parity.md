- Paper (feature): after each UTC day boundary `paper serve` compares every running run with its replay up to ten
  minutes past the boundary (`paper compare --preliminary --until`, a running run's journal cut at that moment, the
  replay stage held to 1.5 GiB and one CPU, at a lower priority than the runners, only while that much Paper memory is
  free). `paper list`, the IDE run row and a release notice name a run that decides unlike its replay for no known
  cause (`parity`), and a run that could not be compared at two boundaries in a row (Gate B, #4825).
- Paper, Live (fix): a run's equity counts a funding settlement stamped on a minute's end from the next minute, as the
  replay's account does. Binance stamps its 00:00 settlements on the whole second, so every comparison over a
  midnight with a position open had one unexplained equity minute.
