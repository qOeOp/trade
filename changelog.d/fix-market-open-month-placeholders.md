- Fix (market): extending the open month restates a stored LAST minute at a placeholder of the month now, or the minute
  on either side of one, as an import of the whole month at once stores it (unless public REST answers nothing of it),
  and keeps as stored a minute only an earlier import's placeholders settled. A placeholder at a new day's first
  minute, or a stored placeholder the added days no longer count as one, no longer refuses `MONTH_EXISTS` and halts
  bars in `market follow`; any other difference still refuses (#5122).
