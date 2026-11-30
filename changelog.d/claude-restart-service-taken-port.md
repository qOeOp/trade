- Ledger: a local ledger service (`ledger init`, `ledger temp`) takes a free port at each start and records it in its
  service.json. A start used to reuse the port of its first start and failed with `LEDGER_START` when another process
  had taken it meanwhile (#3996).
