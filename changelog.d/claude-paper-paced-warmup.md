- Paper and Live warm up hundreds of contracts: before T they pre-read every contract's klines that have closed
  already, and the declared funding history of all contracts in a few requests (`fapi/v1/fundingRate` without a
  symbol). Their reads run on a few shared threads, never one per contract, at half of Binance's per-IP limits.
  At T + 15 s only the minutes that closed since are read. Kline requests ask for at most 499 rows (weight 2, not
  10), and the funding interval is read once for all contracts. A start is slower by the pre-read: about 3 minutes
  for 518 contracts. The warm-up's refusals and deadline are unchanged (#4143).
- The one-minute streams of a pool are subscribed from T − 45 s, after the minutes up to T − 1 min are in the native
  cache: made at T + 3 s, a contract past about the 190th of a Binance connection missed the minute closing at
  T + 1 min and the run was refused `WARMUP_NOT_ADJACENT` (#4143).
