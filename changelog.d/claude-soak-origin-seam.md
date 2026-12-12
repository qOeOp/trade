- Deploy: `TRADE_RESEARCH_ORIGIN` may name a local `file:///` repository only when its path lies under
  `/private/tmp/trade-soak-*` and the deployment's compose project starts with `trade-soak-` (a release soak's own
  project and directory); such a repository's `main` and branch heads are read with the host's `dolt` from a clone,
  never through DoltHub's API. Both deployments (project `trade-ide`) still refuse any origin but a DoltHub repository,
  so the cutover's forced push to DoltHub is unchanged. Owner's approval of this relaxation, verbatim: 「批准」.
