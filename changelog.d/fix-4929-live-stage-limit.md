- Replay (fix): the stages of a comparison's replay (Live's daily comparison and `live compare`, Paper's comparison)
  and of Live's replay at a wallet are limited as a research replay of the same contracts, months and fills is
  (`replay.history.reservation`: twice the measured stage model; 209 contracts over two months get about 4.3 GiB),
  not the workstation's 16 GiB. A stage killed at that limit is replayed once more at the whole limit, as a research
  history test's segment is, so a replay that fills far more than its run is never refused for the sized limit
  alone (#4929).
