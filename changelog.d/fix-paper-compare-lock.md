- Paper (fix): a comparison of a run (`paper compare`, the controller's compare, Live's reconcile) holds the run's own
  lock (`paper-compare-<id>`, the ledger's advisory lock, as `paper seal` does) and first removes the two stage
  containers of exactly its run's names: two comparisons of one run killed each other's stages, and a killed one's
  leftovers failed the next (#5081). A second comparison of the run waits up to 120 s, then is refused
  `PAPER_LIFECYCLE_BUSY`.
