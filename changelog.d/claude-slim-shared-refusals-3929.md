- A validation refused with `CONFIG_MISMATCH` no longer tells the Agent to publish a grid for a runtime contract
  (that check is gone), and the refusal catalogue drops `WITNESS_UNAVAILABLE`, which nothing raises: an unreachable
  timestamp authority stays a witness status reason.
