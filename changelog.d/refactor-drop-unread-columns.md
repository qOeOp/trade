- Breaking: four stored columns nothing read are dropped, with their insert triggers. Research ledger schema
  generation 3 drops `trial_capture.created_at` (#4690). Paper database schema generation 2 drops `paper_file.sha256`,
  `paper_seal.created_at` and `paper_source.created_at` (#4201, #4690). A generation 2 research ledger or a
  generation 1 Paper database is refused with `SCHEMA_MISMATCH`; the upgrade starts the new line's ledger and Paper
  database, and no migration carries old data over. A seal's file hashes are still computed from the content when it is
  written, and a capture's time is still its trial's and its evidence bundle's `created_at`.
