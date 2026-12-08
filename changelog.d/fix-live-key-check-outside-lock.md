- Live (fix): a running run's hourly key check reads Binance with no account lock held and takes the lock only to
  journal what it found: on a stalled network that read (up to minutes) held the lock that STOP, the Live page's
  reads and the release's health probe wait for (#4995).
