- product-doctor: a worktree a doctor killed inside `git worktree add` (git's own lock on it, its directory gone) and
  the empty `doctor-tree-PID-*` folder of a doctor killed after its removal are now removed by the next doctor, and
  doctors add, sweep and remove their worktrees one at a time under a lock in the repository's git folder.
