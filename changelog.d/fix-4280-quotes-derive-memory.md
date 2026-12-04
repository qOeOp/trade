- The quote derivation turns a day's trades into Python values 65,536 at a time and keeps each state change as
  int64s; it used to hold the whole day as Python ints plus a tuple per change (about 200 bytes a trade, over 1 GB
  on a 5M-trade day). On synthetic 3M-trade days an import's peak resident memory fell from 2.39 GiB to 1.60 GiB,
  the quotes byte-identical and the time unchanged (#4280).
