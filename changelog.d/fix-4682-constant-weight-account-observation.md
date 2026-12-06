- Live's account observations weigh the same for any number of contracts: each reads every contract's settings
  (`symbolConfig`) and mark (`premiumIndex`) in one request instead of one per contract, so an entry's, a comparison's
  or a connected start's observation weighs 117 of Binance's 2 400 a minute. Each contract's commission rate is read
  once a process, at its start's read and before that read's account, and later observations record it again (#4682).
- An account observation's 30 s (`LIVE_OBSERVATION_STALE`) count from its first read: the wait for room in Binance's
  minute before it, at most 60 s, no longer counts (the owner, 2026-12-07: "授权"). `require_account_mode`'s 30 s on
  the observation's own age is unchanged. Before, a burst of entries in the minute a warm-up spent its half, or past
  2 400 a minute, ended the run with `LIVE_OBSERVATION_STALE` (#4713).
