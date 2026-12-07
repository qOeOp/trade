- Paper and Live (change): the shared node builder no longer makes a builder it throws away nor sets the data engine
  twice when a Catalog is given; Live drops `with_reconciliation(True)`, which its execution engine configuration
  replaced (it already sets `reconciliation=True`) (#4919 items 1 and 2).
