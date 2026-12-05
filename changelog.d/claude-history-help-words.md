- Every command that reads at `--at` lists `INVALID_REF, UNKNOWN_REF (--at)` among its refusals, as `ledger sql` and
  `ledger review` do: `research history`, `replay report`, `hypothesis compare`, `candidate export` and `evidence
  export` named neither, the others only `UNKNOWN_REF`. `ide.py serve --market` says the IDE also reads the Market
  page's held contracts and plans the History page's tests on that market, not only the Runs page's daily bars (#4179).
