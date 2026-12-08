- Market (fix): `market follow` skips only the kline interval a contract's month refuses with a source conflict, and
  still imports its other intervals. BTCUSDT's stored minutes of 2023-11-10 16:00 UTC differ in price from Binance's
  hourly kline (#5091), which skipped every interval of BTCUSDT 2023-11, daily klines included.
