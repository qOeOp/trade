- Replay (fix): a run comparison finds the position an unfilled exit could close, and the bar inputs within each
  differing group's span, by sorted lookups instead of a scan of every group and every bar; a candidate comparison
  report's split or merged trades are set apart without a list scan. Outputs are unchanged.
