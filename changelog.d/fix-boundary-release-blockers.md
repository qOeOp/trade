- Paper and Live hold a close until its longer periods come from the first close after a subscription on, since a
  subscription counts its close at or before it as come (#5118); a close handed before its minute's alert cancels that
  alert, so a Paper checkpoint or stop no longer refuses on the leftover `boundary-` timer (#5116); and a declared kline
  period with a warm-up count of 0 is checked for `KLINE_INTERVAL_NOT_HELD` like the others (#5120).
