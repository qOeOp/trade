- Fix (market): extending the open month restates a stored LAST minute that the archives hold flat with zero volume,
  or the minute on either side of one, as the placeholder settlement now gives it. A placeholder at a new day's first
  minute no longer refuses `MONTH_EXISTS` on the stored minute before it, which halted bars in `market follow`; any
  other difference still refuses (#5122).
