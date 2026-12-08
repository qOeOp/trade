- Replay (fix): the stages of a comparison's replay (Live's daily comparison and `live compare`, Paper's comparison)
  and of Live's replay at a wallet are limited as a research replay of the same contracts, months and fills is
  (`replay.history.reservation`: twice the measured stage model), not the workstation's 16 GiB. A stage that exceeds
  it fails that comparison with `STAGE_MEMORY_LIMIT` instead of driving the release host into swap; 209 contracts
  over two months get about 4.3 GiB (#4929).
