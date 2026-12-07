- Live (fix): the launch page's reads of a whole-pool candidate answer (#4911). The closing history test check (Live's
  history read, preparation and a validation registration) reads only the decided source's runs of its line instead of
  every participant's, with the same decision: on the workstation's ledger `cs_funding_carry_pool@20` took 1.2 s and
  319 MiB peak instead of 10.3 s and 673 MiB (6 runs loaded instead of 223). The control's history read waits and
  runs at most 60 s, then answers 503 `LIVE_RECORD_UNAVAILABLE` and the page asks again. A read's refusal answers
  400 with its code (404 `LIVE_SOURCE_MISSING`, 503 only while Live cannot read), not 503. The evidence and Paper
  reads take any number of contracts, as a preparation does (the path admitted 100). The page offers the contracts of
  the last research replay that the current month's universe holds and names the rest, as Paper offers them.
