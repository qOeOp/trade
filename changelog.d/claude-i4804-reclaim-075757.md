- A Dolt server that `ledger service run` or `ledger mirror` starts while `TRADE_LEDGER_SERVICE_OWNER` names a process
  now stops once that process is gone, as one `ledger service start` starts already did (#4804); without it, as on
  a host or under compose, nothing changes. `ledger temp`'s help says its service runs until `ledger service stop
  --ledger <profile>`, and research-round says to stop a temporary ledger once its probe is done.
