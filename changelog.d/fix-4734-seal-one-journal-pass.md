- A Paper seal reads its journal once instead of once per reading: the settlements, equity, audit inputs and bar
  counts all come from the one pass that writes the journal by UTC day. A synthetic 394 MB, 1.55M-line journal with 89
  contracts sealed in 35 s instead of 61 s on a workstation, with byte-identical files, and `paper stop` holds the
  lifecycle lock for that much less time. Missing bars take a second pass only when the runner left no stop time in
  its summary or a bar came before the started line, and late bars only when there are more than 1M bar closes (#4734).
