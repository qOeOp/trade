- product-doctor: a worktree `doctor.py` makes for a probe or recheck is locked with its process id, and the next
  one first removes those whose process is gone, so a doctor killed outright (a timeout's `SIGKILL`) no longer leaves
  its worktree registered in the repository.
