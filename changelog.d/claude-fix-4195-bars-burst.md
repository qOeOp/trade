- IDE: a pool backtest's buy and hold on the Equity chart reads its contracts' daily bars at most two at a time, and
  drops the reads not yet sent once the chart closes; it no longer starts one product process per contract at once,
  which left the page's other reads waiting for minutes (#4195).
