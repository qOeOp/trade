- `market follow` drops each raw Binance archive from its cache once the market holds its data and no later import
  reads it (#4247); the cache had kept every closed month's download (140 GiB on the workstation). The first round
  after upgrading drops the archives already spent.
