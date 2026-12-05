- `ledger temp` stopped by SIGTERM after its Dolt service started now stops that service and removes its temporary
  root, as it already did on SIGINT or a failure, instead of leaving a running service no profile names (#4209).
