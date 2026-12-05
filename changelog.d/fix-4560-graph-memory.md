- `research graph`, and every report that derives the measures of a line's runs (`research multiple-testing` and
  `research runs` among them), read those runs in batches of at most 100,000 series rows (daily returns and position
  cycles) instead of all at once or 100 runs at a time, so the graph of a large pool line builds within the Web's
  memory limit; what they show is unchanged. A synthetic 60-run line of 10,000 cycles each held 1027 MiB of rows in
  the graph's read, now 170 MiB, which no longer grows with the number of runs (#4560).
