- Live (fix): the replay stages of Live's comparisons and of the replay at a wallet are limited as a research replay
  of the same contracts, months and fills is (`replay.history.reservation`: twice the measured stage model), not the
  workstation's 16 GiB. A stage that exceeds it fails that comparison with `STAGE_MEMORY_LIMIT` instead of driving the
  release host into swap; a pool of 209 contracts over two months gets about 4.3 GiB (#4929).
