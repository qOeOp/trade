- `research graph` reads a line's runs in batches of at most 100,000 series rows (daily returns and position cycles)
  instead of all at once, so the graph of a large pool line builds within the Web's memory limit; the document is
  unchanged. A synthetic 60-run line of 10,000 cycles each held 1027 MiB of rows in its read, now 170 MiB, which no
  longer grows with the number of runs (#4560).
