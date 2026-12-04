- Paper: a lifecycle command (start, resume, stop, seal, delete) that waited 120 s behind another one is refused
  `PAPER_LIFECYCLE_BUSY`, whose repair is to rerun it once that operation ends, instead of `PAPER_RECOVERY_UNAVAILABLE`
  with its advice to keep the run for diagnosis; the daemon answers it 409 (#4218).
