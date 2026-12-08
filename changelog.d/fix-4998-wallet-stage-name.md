- Live (fix): a wallet replay names its stage containers after its Live root (`trade-live-wallet-<root key>-…`) and,
  under the root's `wallet-replay.lock`, force-removes the two containers of exactly those names before it starts, so
  a stage a killed attempt left (still running or not) no longer fails the next replay. The daily pass and
  `live compare` name their stages `trade-live-compare-<root key>-…`, and the daily pass removes only its own root's
  leftovers (#4998).
