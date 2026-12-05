- A held Live start (resumed around an open position) withdraws the entry orders it inherited when its connected
  account read is refused, it gives the account back, or its observer fails on the first tick. Its native commands
  had no instance in a held start, so the withdrawal asked for no cancel and the entries kept working at Binance
  (#4101).
