- `research status` and `research history` no longer stop with a ZeroDivisionError when a run's daily returns are
  constant and non-zero (such as 0.1 every day): its deflated Sharpe is `null`, as for any constant series. The mean
  pairwise correlation behind `effective_trials` now leaves out a pair with a constant side, which it read as 1.0
  (two equal constant series) or as a rounding-error value near 0, so such runs no longer move `effective_trials`
  (#4686).
