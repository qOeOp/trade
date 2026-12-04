- Paper: a lifecycle command (start, resume, stop, seal, delete) that waited 120 s behind another one is refused
  `PAPER_LIFECYCLE_BUSY`, whose repair is to rerun it once that operation ends, instead of `PAPER_RECOVERY_UNAVAILABLE`
  with its advice to keep the run for diagnosis; the daemon answers it 409, and the release host sends no "could not
  resume" Telegram notice for a resume that only waited and is tried again (#4218).
