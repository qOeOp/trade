- A replay writes its exposure table at zlib's fastest level instead of level 9: a replay holding many positions spent
  about a quarter of its time compressing it (a 303-contract buy-and-hold reference ran 28% more minutes in the same
  time). The table's rows and the run's semantic fingerprint are unchanged; the file is about 30% larger (#4129).
