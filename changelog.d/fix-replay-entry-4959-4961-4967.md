- Research (fix): a validation replay (`replay run --validation`) hands the image's build revision to its main-build
  check; it refused `RUNTIME_NOT_MAIN` on every real image (#4959).
- Research (fix): `registration add` and every replay refuse a reserved runner option (`RUNNER_OPTION_RESERVED`) and a
  window out of order (`WINDOW_INVALID`, `--start <= --trade-start < --end`) before the market export (#4961).
- Research (fix): `replay explore`, `replay precheck` and `replay reproduce` remove their new `--output` directory
  when the trial's write is refused, so the same `--output` can be given again (#4967).
