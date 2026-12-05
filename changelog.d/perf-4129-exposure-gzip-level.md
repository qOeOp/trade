- A replay writes its exposure table at zlib level 6 instead of level 9: a replay holding many positions spent about a
  quarter of its time compressing it, and level 6 writes it about 4.5 times faster for about 4% more bytes, also in a
  precheck capture the ledger keeps. The table's rows and the run's semantic fingerprint are unchanged (#4129).
