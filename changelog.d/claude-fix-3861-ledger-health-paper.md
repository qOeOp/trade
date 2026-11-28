- The release host's ledger answers healthy only once Paper's database answers with the Paper controller's accounts,
  so a new data generation's start step no longer reads Paper's database before the new mirror made it, which failed
  one tick with a release failure notice. `ledger service check --controllers DIR` reads both databases as that
  controller does.
