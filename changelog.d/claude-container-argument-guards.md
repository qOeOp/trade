- A Paper or Live container's checks read each mount as Docker will. A mount source or target holding a comma, quote or
  line break (one that ends a field of Docker's `--mount` value and could drop `,readonly`) is refused, including a
  symlinked source whose real path holds one. The Live egress proxy is refused any mount that holds the exchange
  credential's path (`/run/secrets//binance.json` or the `/run/secrets` directory used to pass). A CPU limit of `0.0`
  or `0.00`, which Docker reads as no limit, is refused like `0` (#4261).
