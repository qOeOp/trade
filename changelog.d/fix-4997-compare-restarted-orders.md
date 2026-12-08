- Live (fix): a comparison of a restarted run reads the orders of a process that began after the newest native
  reports (still running, or killed before it wrote its own) from the journal; it read only those reports, so that
  trading start had no Live orders and each of its replay decisions showed as unexplained (#4997).
