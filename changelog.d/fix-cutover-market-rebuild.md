- Deploy (fix): the cutover into v0.7 archives every deployment's market directory (but its lock) and market import
  builds it anew from the deployment's range, whatever its universe rule (#5095). v0.7 stores months already held
  differently: 1-minute klines from both archives with REST settling them (#5091, #5096), which corrects 2023-11,
  2024-10 and 2025-01. A later line rebuilds again only when its own import does the same (`market/files.py`
  `REBUILT_LINE`). Upgrading drops the old market from use: it stays in the archive until the next generation.
- Market (fix): on Binance incident days the minute just before and just after a run of placeholder minutes is public
  REST's for every contract (the archives hold it with part of its trades), and a kline of a longer interval whose
  price differs from the stored minutes is REST's, which Paper's and Live's warm-up reads; `SOURCE_CONFLICT` only when
  REST holds none. `market import-klines` reports `unlike_minutes`, the REST klines stored that still differ from the
  minutes (#5095).
