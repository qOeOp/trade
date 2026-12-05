- The IDE keeps its History page read (`/api/history`) by the ledger commit and the market's state, so a market
  import that cuts a holdout, backfills a month or changes the planned segments shows on the page without a ledger
  commit or a restart. The state comes from the new light read `market state` (the newest market day and a digest
  of the data files' paths, sizes and modification times), read for up to 30 seconds (#4172).
