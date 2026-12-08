- Live gates each bar, funding settlement, metrics row and source timer as the close ordering hands it to the source: a
  close's later bar is decided on as its own type and an event due with it on no bar, not as the bar that brought them,
  and a minute's alert hands nothing once a stop was asked for, nor a bar of the type a held entry was decided on (#5117). Paper holds a metrics row the Feed hands over
  while a bar is still held until a dispatch after that bar's callback ran, so it sees the fills the bar's orders caused,
  as in a replay (#5123). `paper compare --preliminary` links the market's klines and reads, past each contract's last
  stored kline, those of the periods whose histories the run received from public REST, so such a source compares
  instead of refusing `KLINE_INTERVAL_NOT_HELD` (#5119).
