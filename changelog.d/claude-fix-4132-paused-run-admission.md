- A paused Paper run (unsealed, its runner exited, awaiting the daemon's resume) keeps its source and its memory:
  `paper start` refuses `PAPER_RUN_ACTIVE` for another run of the same source, as while one runs, and memory
  admission reserves the paused run's containers. A second run used to be admitted, and the paused run's resume was
  then refused (another run of the source running, or `PAPER_MEMORY_FULL`) for as long as the new run ran (#4132,
  #4497).
