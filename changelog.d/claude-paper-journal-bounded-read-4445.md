- The Paper controller reads a running run's journal in 4 MiB chunks, keeping only what its readings need from each,
  instead of parsing everything after its offset at once: a controller (re)start no longer needs memory that grows with
  a run's length and pool size, which had a 35 h, ~200-contract pool run's 183 MB journal kill it at its 1 GiB limit on
  every start (#4445).
