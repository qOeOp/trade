- CI (fix): a pull request that changes only the tests `check-native-runtime.py` runs in the built service image
  (Live, Paper's controller, the research mirror) or a test module they import now runs `ide-image`, so those tests
  run on both architectures before the merge (#4936).
