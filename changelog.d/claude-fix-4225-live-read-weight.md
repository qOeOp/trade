- Live's account reads are paced within Binance's 2 400 request weight a minute, at the weights Binance publishes (an
  unfiltered open-orders read weighs 40, a commission read 20), in the budget its kline reads already use; the klines
  keep to half of it, so a warm-up never holds an account read back, and an observation waits before its first read,
  so its reads still answer together. Only a start's and a connected start's observations read each contract's
  commission, the one the comparison uses: an entry's, a comparison's or a stop's observation no longer holds it. A
  burst of entry reads on six contracts used to send 2 860 weight at once (#4225).
