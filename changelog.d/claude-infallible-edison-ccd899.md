- An IDE agent's base URL must name a public host. A loopback, private, link-local (cloud metadata) or reserved
  address, or a name only a local resolver knows (a Compose service such as `paper` or `ledger`, `localhost`,
  `*.internal`, `*.local`), is refused when the agent is saved, and every provider request checks the addresses its
  host resolves to and follows no redirect; a model list used to be fetched from any such URL and its answer shown
  (#4203).
