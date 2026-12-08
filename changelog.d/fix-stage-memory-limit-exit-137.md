- Replay: a stage container that the kernel kills at its memory limit is refused `STAGE_MEMORY_LIMIT` even when Docker
  leaves `OOMKilled` false. An exited stage container with exit code 137 now counts as such a kill. Docker missed the
  flag on 18 of 120 such kills on a hosted runner, which also made the real stage-container test fail at random
  (#5105).
