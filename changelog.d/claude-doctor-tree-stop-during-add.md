- A product-doctor probe or recheck stopped while it creates its worktree no longer leaves that worktree registered:
  the stop waits for `git worktree add` to finish, then the worktree is removed as on any other stop.
