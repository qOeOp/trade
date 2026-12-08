- Live (fix): an egress whose creation was cut short before it joined Docker's bridge no longer makes every Live
  action and release check refuse `LIVE_ACCOUNT_OWNED` until it is removed by hand: the account inventory reads it as
  the run's own, which its next start finishes (#4992).
- Live (fix): a run's containers are verified against the network created since its last removal, and a network a
  launch cut short created is recorded when the next one adopts it, instead of refusing `LIVE_IDENTITY_CHANGED`
  against the removed network (#4993).
- Live (fix): a preflight of a run that was already started (interrupted or unresolved, possibly holding the account
  and exposure) is refused `LIVE_MODE`; it took the run's latest launch, ending its automatic restart and hiding its
  unresolved notice (#4994).
