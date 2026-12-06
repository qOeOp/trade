- Live's account observations weigh the same for any number of contracts: each reads every contract's settings
  (`symbolConfig`) and mark (`premiumIndex`) in one request instead of one per contract, so an entry's, a comparison's
  or a connected start's observation weighs 117 of Binance's 2 400 a minute, beside a warm-up's 1 200. Each contract's
  commission rate is read once a process, at its start's read and before that read's account, and later observations
  record it again. Before, a 40-contract connected start after a warm-up, or twelve entries on fifteen contracts in one
  minute, waited for Binance's minute past the observation's 30 s and ended the run with `LIVE_OBSERVATION_STALE`
  (#4682). A burst past 2 400 a minute, or past 1 200 in the minute of a whole warm-up, still waits inside the 30 s.
