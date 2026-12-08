- Runtime (change): `runtime` sits below `market` and `ledger` in the package layers; the runtime identity's fields and
  its digest-pinned shape check (`runtime.identity.IDENTITY_FIELDS`, `pinned_identity`) live there once instead of a
  copy in `ledger/execution.py` (#4957).
