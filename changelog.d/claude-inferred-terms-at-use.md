- Breaking (market): the market stores exchangeInfo's terms only. A coin exchangeInfo no longer lists trades on
  `inferred` increments computed at use from its first stored month of LAST minutes (the same rule the import used, so
  the values are the same), observed at its first minute; a bar import no longer reports `inferred_terms`, and a
  universe month's candidates include every contract traded in its look-back. A backfill of a delisted coin's earlier months
  recomputes its terms from the new first month. A stored `inferred` terms row now fails the terms file's row rules,
  and reading one refuses `CHECK_FAILED` (the import, an export or coverage of that contract, the quote import). Upgrade: the 0.7.0 cutover rebuilds the market or rewrites `instrument.parquet` without its `inferred` rows (30 rows in today's market, #5095)
  (docs/plans/venue-klines-20261208.zh.md, step 6).
