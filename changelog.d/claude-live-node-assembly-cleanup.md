- Paper and Live (change): the shared node builder no longer makes a builder it throws away nor sets the data engine
  twice when a Catalog is given; Live drops `with_reconciliation(True)`, which its execution engine configuration
  replaced (it already sets `reconciliation=True`); the Live Observer is allocated with its own configuration, as the
  Closer is, so its strategy ID is `LIVE-OBSERVER` from construction rather than from registration (#4919 items 1, 2
  and 9).
