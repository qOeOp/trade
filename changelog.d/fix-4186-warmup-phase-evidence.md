- A Paper or Live runner log now shows where a warm-up spent its time: a `warm-up phases` line when every contract's
  warm-up is over and one at the first WARMUP_TIMEOUT, with how many contracts reached each phase (prime read,
  requested and answered, read at T, requested, complete) and when, how many are in each phase now, and the lag of a
  one-second timer on the node (a second line gives it for the minute after); the pre-read line gives its duration,
  and a WARMUP_TIMEOUT names the phase its contract was in (#4186).
