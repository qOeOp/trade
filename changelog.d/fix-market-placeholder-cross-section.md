- Fix (market): a bar import finds placeholder minutes across every contract eligible in the month, whichever ones
  `--symbols` names, and none where fewer than 10 liquid contracts hold the minute, so a subset import stores the rows
  an import of every contract does; a `--symbols` import now downloads every eligible contract's LAST minute archives
  of the month (#5131). The import reports `placeholders_unsettled`: new placeholder minutes that keep the archive's flat
  row because public REST answers nothing of them (#5132).
