- Live (fix): a long run's page and daily summary keep each working order and open position, however many order and
  position events came after it, and no longer show the run's first order or position as still open once its end
  left the rows read: the journal reader keeps the rows of each order and position not ended, not the first of all
  of them (#4996).
- Live (fix): the daily summary's `Fills` counts every fill of the day in the run's journal, not only those among the
  latest 200 order rows the page shows, and the "entries are open" notice follows a long closed spell whose held
  entries outnumbered those rows (#5001).
