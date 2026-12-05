- The product also runs from a release bundle: a root without `.git` whose environment states the release's commit
  in `TRADE_RELEASE_COMMIT` (40 hex) and its replay image digest in `TRADE_RELEASE_RUNTIME`, as the generated release
  script sets them. Its runs record the stated commit as `product_commit`; research and validation gates pass without
  git; without `--runtime` it replays on the stated image (`RUNTIME_UNAVAILABLE` when none is stated); runtime build
  checks keep their local checks and skip origin's history. Nothing is verified against GitHub: edited unpacked
  files or a stale bundle are not detected. A checkout ignores both variables and keeps every rule.
