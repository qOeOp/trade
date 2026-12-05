- The IDE keeps its History page read (`/api/history`) by the ledger commit and the market's newest day, so a market
  import that cuts a holdout or changes the planned segments shows on the page without a ledger commit or a restart;
  the market's newest day is read for up to 30 seconds with the new light read `market day` (#4172).
