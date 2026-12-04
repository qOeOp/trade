- The Overview page's 24-hour liquidation record expires events incrementally (a heap on arrival time) instead of
  rebuilding its list and key set on every pushed message once the window rolls; with 30,000 events in the window,
  1,000 messages took 1.2 s and now take under 1 ms. What it holds and sums is unchanged (#4273).
