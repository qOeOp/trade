- `line select` states the line's veto years (`veto_years`: each year from the development period's start back to
  where the start's precheck data begins, `whole` or part), so a line whose data leaves it no whole veto year is
  told at opening that its closing test judges the holdout alone. In `line history` and `research history`, a
  participant whose run required data or named contracts the start did not, and so cannot replay a whole veto year
  of the line, has that year named in its summary's `veto.uncovered` instead of
  dropping it silently.
