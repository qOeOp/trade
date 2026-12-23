# Earlier ledger generations

Each earlier version line (`v0.<minor>`, from 1.0 `v<major>`) left its ledger as an archive when the
next one began. Read each with SELECTs only, through `ledger_sql` with
`line` the version line's name (its own schema); `LINE_NOT_FETCHED` means the ledger has no archive of it,
so name it unread in the judgment below. Besides the notice codes [lifecycle.md](lifecycle.md) takes, it informs hypotheses and is never a record, figure or source of this ledger. Read
no more than below, and replay, recompute or `research_history` nothing of it.

- **No look-ahead.** The new line's holdout is the 8 quarters `line_select`'s description gives. Read an
  old research line (`research_line`; this ledger's closed lines too) only if its `dev_end` is no later than that holdout's start, and of it only
  its research registrations' bodies and the judgments (`judgment`) created before its first
  `history` trial. Never its `line_close` summary (`line_list` or `research_state` with `full`), history trials ending after
  that start, or anything later: they report the 8 quarters after its `dev_end` and beyond.
  What this session already saw counts as read.
- **No fitting.** Carry per hypothesis its mechanism, contracts and inputs, its verdict as its
  interpretation states it (falsified, no detectable effect at the difference the comparison could
  detect, promising in development) and branch, registration and trial ids; never a parameter
  value, threshold, grid point, chosen variant or old source as a start or starting value. The one
  exception is a fusion: an old closed line's candidate rule, its
  parameters with it, merged as one registered change, chosen only on its history trials whose
  `trade_end` is no later than the holdout's start (veto, control), its earlier trials counted as below.
  A line `research_history` marks `reread` (opened before the closing rule) shows verdicts under a rule
  it never ran under: read its cells' readings, never its verdicts, as evidence for a direction.
- **No repeat.** A change an old line replayed on months this line's development period holds,
  with the same contracts and inputs, is decided. It is registered again only for a named reason
  since: a changed universe rule, a fixed replay defect its result depended on (`CHANGELOG.md`), or
  inputs or months newly available. A decided change excludes only itself, not its direction. A
  re-test or fusion first records those earlier trials as a search_exposure judgment (`--variants K`, K
  those trials), so `research_status` counts them.

Before the line's first registration, write a priority judgment on it whose body begins `Earlier
generations.`: version lines and `ledger_commit` read, those unread (`LINE_NOT_FETCHED`), old research lines skipped and why, and by mechanism family,
per hypothesis its verdict and ids, decided ones marked. Later rounds read that judgment, not the lines.
