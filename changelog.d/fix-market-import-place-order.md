- Market (fix): a bar import places the month's funding and terms before its universe members and the bars last, so a
  crash between two renames can no longer name a month's last market day before the terms it reads (#5004). The
  import lock removes every file the import and its quote or aggTrades workers wrote and did not place, also when the
  import is refused or interrupted, and releases the lock only after the workers have stopped (#5005).
