- Fixed: `research register` and the replay entry refuse (`USAGE_ERROR`) an `--execution` value the runner refuses,
  before any market export or container start; before, registration accepted it and the runtime refused it later.
  Registration now reads `--start`, `--trade-start`, `--end`, `--execution` and `--metrics` with the runner's own
  declarations instead of restating them (#3872).
