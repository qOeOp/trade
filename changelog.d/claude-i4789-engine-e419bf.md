- A replay's capital observation finds the positions closed since the last label from those open at it, reading every
  closed position ID only when a position opened and closed between two labels; it read them at every close, so its
  time grew with the square of the run's positions (#4789). A replay's completed warm-up drops its histories and
  settlements as Paper's and Live's do instead of holding them for the whole run (#4790), and the replay no longer
  holds the history timestamps and funding settlements it planned with while it streams; `first_start` returns the
  earliest minute when it qualifies without gathering every later candidate first (#4792).
