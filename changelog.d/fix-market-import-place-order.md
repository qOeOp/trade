- Market (fix): a bar import places the month's funding and terms before its universe members and the bars last, so a
  crash between two renames can no longer name a month's last market day before the terms it reads (#5004). A
  contract file a quote or aggTrades worker wrote and the import could not place is removed when the import lock is
  released, and the lock is released only after the workers have stopped (#5005).
