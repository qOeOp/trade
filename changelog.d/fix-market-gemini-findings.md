- Fix (market): extending the open month settles placeholder minutes and their neighbours only from its first new
  minute, so a placeholder at a new day's first minute no longer refuses `MONTH_EXISTS` on the stored minute before
  it and halts bars in `market follow` (#5122).
- Fix (market): `market import-klines` takes a window no kline archive holds yet from public REST instead of storing
  nothing (#5121); a kline REST settles is counted under `rest` only, and `checked` leaves out `unlike_minutes`, as
  `--help` says (#5126).
- Fix (market): `market bars --timeframe <interval> --limit N` returns an empty page with `next_start` for a page
  before the contract's first stored kline instead of refusing `KLINE_INTERVAL_NOT_HELD` (#5124).
- Fix (market): `market follow` keeps a longer interval's kline archives in the cache until the kline table holds
  them (#5126).
- Fix (deploy): the v0.7 cutover rebuilds a market holding bars but no universe members yet (#5125).
