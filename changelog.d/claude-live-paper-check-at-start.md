- Live refuses `LIVE_PAPER_UNRECONCILED` at a run's first start, before any key or container, instead of at
  preparation, so the read-only account check reads the wallet (the one a replay must start near) while the Paper run
  is still being compared; the Live page opens Check account without a reconciled Paper run and keeps Start shut until
  the Paper row passes. An interrupted run started again as itself is not asked again (#3894).
