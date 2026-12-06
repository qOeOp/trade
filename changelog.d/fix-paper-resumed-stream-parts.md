- A Paper stream resumed on a contract switch no longer reads on after the page has closed it. Switching through
  several contracts of a long pool run used to leave one full journal read running per switch (about 12 s each on a
  two-day 209-contract run). A running run's resumed stream now checks the page's last line from the nearest
  journal mark first, then sends its first batch in parts, as a whole stream does. A sealed run's stream marks
  each block it reads while it resumes. A page that holds the run takes in a first batch once all of it has
  arrived, so its trades, bars and the Account view's closes no longer shrink to a first part meanwhile (#4659).
