- Paper and Live warm up a pool of hundreds of contracts on a slow host: on the release host the warm-up of a
  209-contract pool finished no contract within 45 s of T and the run was refused `WARMUP_TIMEOUT` (#4143). Fixed:
  - Each contract's prime is requested once. A slow node delivered the timer events it had queued before the timer
    was cancelled, and each requested the prime again (about 70 times a contract); the first live minute's check
    waited for every answer.
  - Binance REST reads share one opener per proxy, instead of loading the CA certificates into a new TLS context for
    every read (a quarter of the warm-up's CPU).
  - At T the one-minute klines prime already made into bars are not made again; only the minutes read since are.
  - An answer is compared with the bars written without `to_dict`, which decodes JSON (40 % of a slow node's event
    loop).
  - A Paper runner's CPU limit is 2, not 0.5. It is a limit, not a reservation; CPU is not admitted.
