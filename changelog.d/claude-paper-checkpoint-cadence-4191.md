- A Paper runner's per-second checkpoint hashes only the journal bytes appended since the previous cut instead of the
  whole `events.jsonl` (300 MiB: 144 ms to 0.08 ms per cut on the node thread), and its native cache logs at the
  warning level, so a SAVE every second no longer adds a line to the runner log (#4191).
