- Ledger: a local ledger service (`ledger init`, `ledger temp`) whose port another process took while it was stopped
  now restarts on a free port and records it in its service.json; `ledger service start` used to fail with
  `LEDGER_START` (#3996).
