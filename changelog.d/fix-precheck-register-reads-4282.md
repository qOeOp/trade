- `registration add` (and a binding's check of its registration) reads and parses the sources with a failed review
  once for the whole grid instead of once per grid source. Refusals are unchanged; on a temp ledger with 150 failed
  candidates of 12 KB, registering a 5-source grid went from 2.8 s, 755 parses and 9.1 MB of source read to 0.8 s,
  155 parses and 1.9 MB (#4282).
