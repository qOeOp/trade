- A Paper run whose runner Docker killed at its memory limit is sealed `OUT_OF_MEMORY` by the daemon instead of resumed
  into the same limit (or retried on every pass when its checkpoint was dirty), and `paper resume` refuses it
  `PAPER_RECOVERY_UNAVAILABLE` (#4215).
