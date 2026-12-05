- A replay writes its exposure table at zlib level 6 instead of level 9: a replay holding many positions spent about a
  quarter of its time compressing it, and level 6 writes real precheck tables about 6 times faster for 4-7% more bytes,
  also in a precheck capture the ledger keeps. The table's rows and the run's semantic fingerprint are unchanged (#4129).
