- CLI (fix): `replay report --directory` without `--trial-id` refuses `--review`, `--reproduction`,
  `--reproduction-trial`, `--tables`, `--exposures` and `--at` (`USAGE_ERROR`) instead of ignoring them (#4969).
- CLI (fix): `ledger service` refuses an option its action does not read (`USAGE_ERROR`): the run options on start,
  stop, status and check, `--controllers` on start, stop and status, `--ledger` on run (#4970).
- CLI (fix): `paper defaults` no longer takes `--ledger`, which it never read; `paper serve` stops passing it (#4971).
- CLI (fix): a non-finite number prints as `null`, so every result is JSON (RFC 8259) (#4973).
