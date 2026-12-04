- A Paper run's `missing_bars` reading now counts, per contract, every one-minute bar due between the run's input
  start and its stop that the run did not receive: a feed that comes up late or drops before the stop, and a contract
  that never gets a bar, used to read 0, since only gaps between two received bars were summed (#4216).
