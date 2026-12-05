- The IDE page opened with a link to a research line the ledger does not have (`?line=`) or to an unknown or
  malformed commit (`?at=`) no longer tells its reader to run CLI commands (one of them `line select`, a ledger
  write): it offers the ledger's lines to draw (the page without a line while none are read, or on a ledger with
  none), or a link to the ledger's head (#4120).
