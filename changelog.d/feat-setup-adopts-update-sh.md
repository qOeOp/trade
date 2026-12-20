- Distribution: the setup container adopts a `deploy/update.sh` deployment that runs the very release being prepared, once its owner has moved the env file to `$TRADE_DATA/deploy/.env` and run one update from it (`deploy/README.md`, "Handing a workstation to the setup container"). It reads the ledger's line with the release's own code first, and on a Mac it adds the backup location's disk choices. It refuses:
  - a ledger of an earlier line (`ADOPT_ACROSS_LINES`);
  - a deployment on another commit (`ADOPT_OTHER_REVISION`, which gives the `--revision` to update to);
  - an unhealthy ledger, a pending cutover, and an env file that names another data directory.
  Adoption never cuts over and never moves to an older commit. An interrupted adoption is resumed as one. `NOT_MANAGED_HERE` now gives the owner's commands. Upgrade drops: `deploy/update.sh` refuses a deployment the setup container installed or adopted.
