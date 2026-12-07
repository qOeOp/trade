- Ledger (fix): an operation ID reused with another request is refused `OP_ID_CONFLICT` instead of replayed:
  `paper start` now compares `--duration-seconds`, `candidate publish` the description and difference (a republish
  of the same source with another description is now refused `SOURCE_EXISTS` rather than replayed), and
  `market lifecycle` the bundle and its content.
- Ledger (fix): `ledger init --service-root` takes an existing empty directory and refuses `PATH_EXISTS` for one
  that holds files but no service, instead of crashing with `FileExistsError`.
