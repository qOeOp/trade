- IDE: when the Paper daemon answers but cannot read its runs (its database or Docker not answering:
  `LEDGER_UNAVAILABLE`, `RUNTIME_UNAVAILABLE`), the page calls Paper offline after a second refusal, on desktop and
  phone, and keeps the last listing as its last facts instead of showing it as current with a notice every poll; the
  Runs page and toolbar say "Paper not answering" rather than that the daemon is offline (#4165).
