- `market follow` runs each round in a process of its own that exits with the round, so the import service gives
  the round's memory back while it waits for the next one (#4822).
- The remote deployment's ledger runs its Dolt server with `GOMEMLIMIT=768MiB`, so it no longer keeps a heap near its
  2 GiB cap for a ledger of a few hundred MiB (#4823).
