- Paper and Live read metrics within Binance's 1 000 `futures/data` requests in 5 minutes per IP (4 a row and contract:
  the rows of 250 contracts a period), and so does a Paper recovery's back-fill, which waits for them. A Feed read past
  the limit waits for a later tick without holding one of the reads' shared threads, and a row it cannot read by the
  time the next is due is skipped with a warning, never handed over late. A run following 300 contracts' metrics used
  to send 1 200 requests at once, and a recovery's back-fill as many (#4226).
