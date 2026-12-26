# Identity changes

Read after the replay image (it changes only with the replay code or its locked dependencies, not
with Paper or Live), the market data, the runtime contract or the line's execution environment (`--execution`), its trade ticks (`--trade-ticks`), its metrics
(`--metrics`), its klines' taker buys (`--kline-flow`), its premium index (`--premium-index`) or its index price (`--index-price`) change, so that earlier runs no longer share the execution identity of new ones.

- Move a run before a comparison or recommendation reads it: a control before a registration
  compares against it, the recommended candidate and its control before a recommendation. A run
  nothing reads stays behind, out of the line's comparison table until it moves.
  `research_state` with `line` lists `runs_behind_image` and `current_image`.
  Replay each, one at a time and with memory to spare: `replay_reproduce` with `trial_id`, `image`
  `<current_image>` and a new workspace directory as `output`; remove each directory afterwards. On success
  the run has the same fills, positions, exposures and daily returns (`replay_reproduce`'s description): it
  stays a control, its p values and the recommendation stand, and the replay is no new test. Report `tables_differing` (account and order tables) to
  the user as what changed; they decide nothing.
- A `REPRODUCTION_MISMATCH` saying the image computed no semantic fingerprint compared
  nothing: report its reproduction trial and native and audit exits and diagnose that trial, not a
  changed result or the run as history. Any other means the result changed: list each run and its
  tables for the user. That run is history under the new identity, and so are its p values; never
  carry them forward or rewrite them. Other runs that moved keep their standing.
  `REPRODUCTION_CONFIG_DIFFERS` means the configuration changed: the run stays on its image; a line
  that needs it cannot continue (below).
- When a run needed for the line did not move and the conditions are the same (contract,
  configuration and inputs), rebuild it with a new `retry_of` registration, the control first; keep
  its research declarations, grid, configuration and inputs unchanged, cite fresh matching source
  reviews, and replace a control only with its comparable rebuilt source. Then recommend again from
  comparable, economically available evidence, and add the new recommendation and its trade-offs as
  a judgment and tell the user.
- A source with one earlier traded precheck and no registration: `replay_precheck` it on the new image
  with the same contracts, window and market day, and cite that precheck's passed review. Any other
  traded precheck, but the one more [source-review.md](source-review.md) allows, leaves
  `SOURCE_ALREADY_EXPOSED` whichever is cited.
- Otherwise the line cannot continue: return to `research-start` for a line under the new identity.
  The new line starts from a template root or a candidate revision with a
  substantive change; never edit unrelated bytes to get past `SOURCE_EXISTS` or the exposure check.
- A passed engine parity pairing holds only for what was paired.
  Write "the engine's behaviour did not change for this pairing"; never extend it to other
  candidates, contracts or windows, call it an endorsement of the strategy or economic evidence, or
  describe an adaptation difference as an economic improvement.
