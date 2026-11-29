- Breaking (replay): a runtime image's `--describe` probe, the inspection each trial stores in its runtime record, a
  replay's `summary.json` identity and Paper's identity give the runtime source hashes as one `source_files_sha256`
  map keyed by file path (`engine/run.py`) instead of one named field per file (`runner_source_sha256`), and no
  longer carry `source_file_paths`. `RUNTIME_SOURCE_PATHS` in `engine/config.py` is a literal tuple of paths. The
  upgrade drops the earlier shape: an image built before this version is refused as `RUNTIME_MISMATCH`, and an image
  of this version is refused by an earlier CLI (`RUNTIME_PROBE_INVALID`).
