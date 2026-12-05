- Breaking: Paper database schema generation 2 drops three stored columns nothing read: `paper_file.sha256`,
  `paper_seal.created_at` and `paper_source.created_at` (with their insert triggers). A generation 1 Paper database is
  refused with `SCHEMA_MISMATCH`; the upgrade drops its runs with the old line's data generation, and no migration
  carries them over. A seal's file hashes are still computed from the content when it is written (#4201).
