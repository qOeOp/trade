- Live: a held start whose inherited stop filled at Binance (its fill dropped by rc7's reconciliation) asks Binance
  natively for the run's open orders before it ends `held_flat`, so the stop's fill closes the native cache's position
  and the next start trades instead of ending `venue_flat` at once (#4025).
