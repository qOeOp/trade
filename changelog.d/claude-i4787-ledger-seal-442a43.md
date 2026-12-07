- A Paper or Live seal reads the MARK minutes of a contract's held funding settlements in one request per 1500 minutes
  instead of two per settlement (a kline read no longer asks for the empty page past its range), so a long
  multi-contract seal holds the Paper lifecycle lock for less time, with the same settlements (#4787)
- A replay seal reads its exposure report twice instead of five times and builds the equity path once instead of
  twice, with the same report, daily and cycle rows (#4794)
