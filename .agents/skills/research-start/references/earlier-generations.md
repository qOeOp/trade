# Earlier ledger generations

Each earlier version line's ledger is the branch of that line's name (`v0.<minor>`, from 1.0
`v<major>`) of the repository `ledger service status` gives as `remote`. Read each in a scratch
clone under /tmp (`dolt clone --branch v0.5 --depth 1 REMOTE /tmp/gen-v0.5`) with SELECTs only,
through `dolt sql -q` (`dolt log` and `dolt reflog` wait in a pager): it informs hypotheses and is
never a record, figure or source of this ledger. Read no more than below, and replay, recompute or
`research history` nothing of it.

- **No look-ahead.** The new line's holdout is the 8 quarters `line select --help` gives. Read an
  old line (`research_line`; this ledger's closed lines too) only if its `dev_end` is no later than that holdout's start, and of it only
  its research registrations' bodies and the judgments (`judgment`) created before its first
  `history` trial. Never its `line_close` summary (`line list --full`), validation trials, history trials ending after
  that start, or anything later: they report the 8 quarters after its `dev_end` and beyond.
  What this session already saw counts as read: a session that ran or read any of these (a closing
  `line history`, `research history`, a validation, a summary) designs, offers and researches no line whose
  holdout starts before they end. It tells the user once that a fresh session started with
  `research-start` opens that line; if the user keeps the line here, its `Earlier generations.`
  judgment names the old lines and segments this session saw.
- **No fitting.** Carry per hypothesis its mechanism, contracts and inputs, its verdict as its
  interpretation states it (falsified, no detectable effect at the difference the comparison could
  detect, promising in development) and branch, registration and trial ids; never a parameter
  value, threshold, grid point, chosen variant or old source as a start or starting value. The one
  exception is a fusion (research-round's feedback.md): an old closed line's candidate rule, its
  parameters with it, merged as one registered change, chosen only on its history trials whose
  `trade_end` is no later than the holdout's start (veto, control), its earlier trials counted as below.
- **No repeat.** A change an old line replayed on months this line's development period holds,
  with the same contracts and inputs, is decided. It is registered again only for a named reason
  since: a changed universe rule, a fixed replay defect its result depended on (`CHANGELOG.md`), or
  inputs or months newly available. A decided change excludes only itself, not its direction. A
  re-test or fusion first records those earlier trials as a search_exposure judgment (`Evaluated variants:
  K`, K those trials), so `research status` counts them.

Before the line's first registration, write a priority judgment on it whose body begins `Earlier
generations.`: branches and heads read, old lines skipped and why, and by mechanism family,
per hypothesis its verdict and ids, decided ones marked. Later rounds read that judgment, not the branches.
