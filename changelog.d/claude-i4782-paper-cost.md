- Paper (fix): a running checkpoint cut takes at most a tenth of the runner's loop (a cut that took d seconds waits
  9d before the next; a cheap cut still comes every second, the pause's final cut is never put off); a data dispatch
  reads only the sources that hold a callback; the stop and a recovery parse only the journal lines that can be
  `resumed` or `bar` lines.
