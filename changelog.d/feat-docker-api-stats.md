- Deploy (change): the Paper controller's Docker API proxy (`docker-api`) also passes `GET /containers/<name>/stats`,
  read-only (POST stays refused). The deployed proxy runs the digest pinned in `deploy/compose.yaml`; the pull request
  that moves that pin also adds its one caller, Paper's admission reading the memory containers use now.
