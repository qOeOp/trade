- IDE (change): the research graph service imports the product's standard-library `shared` HTTP helpers (its quiet
  server, the strict Content-Length read and the Unix-socket client Live's reconciliation also uses) instead of
  keeping its own copies; `ide` may import `shared.http` and nothing else, and no product package imports `ide`.
