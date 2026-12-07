- Sealing or deleting a Paper run keeps its directory, and says why, while Docker will not remove its network, so the
  next round retries it instead of leaving a bridge network behind for good (#4788). A running run's readings read its
  journal lines once and no longer count missing and late bars they then discard (#4786). `paper compare` and
  `live paper-compare` read a sealed run's journal from its compressed files on each pass instead of holding it whole;
  the comparison still holds the run's bars and kline events (#4783).
