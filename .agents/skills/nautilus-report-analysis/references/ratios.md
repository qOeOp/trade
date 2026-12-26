# Ratios

- Compute ratios with the pinned engine's statistic classes (`nautilus_trader.analysis`:
  `SharpeRatio`, `SortinoRatio`, `CalmarRatio`, ...) through
  `calculate_from_returns` on the drill-down tables' (`replay_report` with `tables: true`) daily returns as
  `{ts_event_ns: return}`: UTC calendar days of the trade window, no warm-up, annualized over 365 days (`SharpeRatio(365)`; the default is 252).
  Add no other analysis library.
  The whole-window Sharpe matches the report's `sharpe_365`; a difference means your computation
  is wrong, so find it. An HTML tearsheet, only when the user asks for one, is built with
  `nautilus_trader.analysis.create_tearsheet_from_stats` from these trade-window statistics and
  written under /tmp.
- A deflated Sharpe is read, never computed or counted yourself. For a run in its line's comparison
  table, read its `deflated_sharpe` in `research_status` with `line`: one end at
  `multiple_testing`'s `effective_trials`, the other at its `trials_with_sweeps`, both with its
  `daily_sharpe_variance`; report the range with both counts, `research_trials`, `mean_squared_correlation`,
  the variance and the days. For a candidate picked by its closing history results, read both in its
  `summary.holdout` in `research_history` with `line` and `holdout: true`: `deflated_sharpe` at `discount`'s `trials`
  and `deflated_sharpe_with_prior_trials` at its `trials_with_prior`, with its variance. Cite the ledger commit;
  never one end alone. The only gates are the closing rule's: development on the effective-trials end
  (`development_passes`) and the holdout on `deflated_sharpe_with_prior_trials`, at least 0.5
  (`passes`, null when undecided); no other bar.
