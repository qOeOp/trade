- Paper and Live read metrics within half of Binance's 1 000 `futures/data` requests in 5 minutes per IP (4 a row and
  contract: the rows of 125 contracts a period). A read past that waits for a later tick without holding one of the
  reads' shared threads, and a row it cannot read by the time the next is due is skipped with a warning, never handed
  over late. A run following 300 contracts' metrics used to send 1 200 requests at once (#4226).
