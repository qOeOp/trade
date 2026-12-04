- Paper and Live of a source declaring a one-minute history (`{"1-MINUTE": n}`) get its first bar at the warm-up;
  it was never read, and the run waited for it until `WARMUP_TIMEOUT` (#4222).
- `replay reproduce` and `replay reseal` reproduce a history run as the other sealed runs; they replayed it and
  always refused `REPRODUCTION_MISMATCH` (#4241).
