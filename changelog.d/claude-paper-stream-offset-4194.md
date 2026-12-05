- A running Paper run's stream no longer reads and parses the whole `events.jsonl` on every reconnect or contract
  switch: the daemon's followed journal keeps a mark about every 4 MiB, a resumed stream starts reading at the last
  mark the page holds, and the first batch is filtered a chunk at a time (a 110 MiB, 200-contract journal: reconnect
  1.5 s and 514 MiB peak to 68 ms and 32 MiB) (#4194).
