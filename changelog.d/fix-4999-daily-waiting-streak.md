- Live (fix): a daily comparison that waits for the market's import (`COMPARE_UNCOVERED`) between two failed days
  keeps the failure count, so the second day still sends the repeated-failure alert; it restarted the count at 1
  (#4999).
