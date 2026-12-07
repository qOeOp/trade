- The IDE agent's provider requests check the addresses a host resolves to in the connection's own lookup, so a
  host whose DNS answers a public address to the check and a local one to the connection (DNS rebinding) no longer
  reaches this machine (#4834).
