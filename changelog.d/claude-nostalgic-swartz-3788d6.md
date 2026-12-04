- `replay reproduce` of a run with no recorded semantic fingerprint (an invalid run), or of a precheck without one,
  is refused `TRIAL_NOT_FINGERPRINTED` before it replays; it wrote an explore trial that exposed the run's source,
  so its registration's `retry_of` was refused `SOURCE_ALREADY_EXPOSED` for good (#4239).
