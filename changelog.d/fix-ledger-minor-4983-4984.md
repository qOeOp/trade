- Paper (fix): a run whose equity reached zero seals: the daily return of each day after it is 0 instead of a
  division by zero that stopped the seal and the live readings (#4983).
- Paper (fix): `missing_bars` counts each contract's missing bars on their own; one contract's off-grid bars no longer
  offset another's missing ones (#4984).
- Paper (fix): the Paper database's writer may DELETE only from `paper_file`, `paper_seal` and `paper_run`, the tables
  `paper delete` removes a run from; a database created before keeps its grants (#4984).
- Ledger (fix): a replayed `seal_capture` with other table hashes than the stored capture refuses `BUNDLE_EXISTS`, and
  a replayed reseal names the commit that wrote it (#4984).
