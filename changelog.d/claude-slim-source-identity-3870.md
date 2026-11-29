- Breaking (replay): a runtime image's `--describe` probe, and the inspection each trial stores in its runtime record,
  key `source_files_sha256` by file path (`engine/run.py`) instead of one named field per file
  (`runner_source_sha256`), and no longer carry `source_file_paths`. `RUNTIME_SOURCE_PATHS` in `engine/config.py` is
  a literal tuple of paths. The upgrade drops the earlier shape: images built before this version are refused as
  `RUNTIME_MISMATCH`, and trials stored with it are not read (they stay on the previous line's ledger).
