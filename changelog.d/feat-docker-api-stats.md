- Deploy (change): the Paper controller's Docker API proxy (`docker-api`) also passes `GET /containers/<name>/stats`,
  read-only, so the controller can read the memory containers use now. It is a step toward deriving Paper's admission
  from the host instead of fixed sizes; nothing calls it until the pin in `deploy/compose.yaml` moves.
