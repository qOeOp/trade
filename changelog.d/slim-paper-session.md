- Paper: the runner (`python -m engine.paper`) always runs with its native recovery binding and refuses to start
  without `recovery.json` beside the strategy file (`PAPER_RECOVERY_UNAVAILABLE`), which `paper start` writes before
  every launch; the no-binding path no launch took is gone. Runs started by `paper start` or `paper resume` behave as
  before (#4000).
