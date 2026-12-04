- The IDE reads a pinned commit's hash once per ledger history instead of starting a `ledger sql` process on every
  page request that names it (view, events, lines, history, readings); a replaced history reads it again (#4278).
