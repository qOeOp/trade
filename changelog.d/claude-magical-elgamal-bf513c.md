- The workstation's `ledger`, `paper` and `ide` compose services (and the release host's `ledger`) now drop every Linux
  capability and set `no-new-privileges`, as `market-import`, `docker-api` and the release plane already did. `ide`,
  which runs as root, keeps only `DAC_OVERRIDE` to read the reader `service.json` (0600 under `TRADE_UID`), as the
  release host's Web does. Takes effect when `deploy/update.sh` recreates the services (#4202).
