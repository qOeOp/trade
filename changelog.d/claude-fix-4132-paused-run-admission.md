- `paper start` refuses `PAPER_RUN_ACTIVE` while an earlier run of the same source is paused (unsealed, its runner
  exited, awaiting the daemon's resume), as it does while one runs: the second run used to be admitted, and the paused
  run's resume was then refused for as long as the new run ran (#4132).
