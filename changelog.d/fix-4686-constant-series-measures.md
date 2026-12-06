- `research status` and `research history` no longer stop with a ZeroDivisionError when a run's daily returns are
  constant and non-zero (such as 0.1 every day): its deflated Sharpe is `null`, as for any constant series. The mean
  pairwise correlation behind `effective_trials` now leaves out a pair whose side is constant on their common days
  (two equal constant series read as 1.0 before) (#4686).
