- A data generation cutover's archive checks every folder it moves before it moves the first: a source on another
  file system, a `dolt`, `dolt/paper`, `ledgers`, `dolt-backups` or `market` that is a symbolic link, or a file whose
  archived copy already exists is refused with nothing moved. A `dolt-backups` on another disk used to be refused only
  after the ledger's folders had moved; a symlinked one was skipped, leaving the old Paper backup where the new ledger
  backs up, and a symlinked market was kept whatever its universe rule; a resumed pass replaced an archived file of
  the same name (#4180).
