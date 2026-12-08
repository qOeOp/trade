- Market (feature): a `kline` table holds Binance's own LAST klines of 3m to 1d, one file per contract month, imported
  through each contract's stored minutes by `market import-klines --month --intervals` from the same archives and REST
  as the minutes. A kline whose bucket holds every minute must have the open, high, low and close those minutes give
  (`SOURCE_CONFLICT`); volume is not compared. `market follow` keeps 15m to 1d current without being asked, and any
  other interval once the market holds it. Nothing reads the table yet (docs/plans/venue-klines-20261208.zh.md, step 2).
  `market import` no longer reads the exchange's daily klines to report derived-vs-exchange findings: its
  `derived_findings` key is gone.
