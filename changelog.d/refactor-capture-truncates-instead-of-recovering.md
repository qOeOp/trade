### Changed

- An execution capture keeps the head and tail of an output log over 1 MiB and the first 1000 findings of an audit
  result with more (with the total, and the original's length and hash), so a replay's capture stays inside its
  limit. The working directory then holds the bounded file, with the original beside it as `<name>.full`; a capture still over it is refused, writes nothing, and its trial is taken up again by the same replay,
  instead of being sealed as an invalid run with a `trial-<id>-recovery` bundle (ceremony audit C2, #5448). Runs
  sealed that way before stay as they are.
