- `replay reproduce` of a run with no recorded semantic fingerprint (an invalid run) is refused `RUN_NOT_FINGERPRINTED` before it replays;
  it wrote an explore trial that exposed the run's source, so its registration's `retry_of` was refused
  `SOURCE_ALREADY_EXPOSED` for good (#4239).
