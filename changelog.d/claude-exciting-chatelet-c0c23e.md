- Paper reads Binance's contract terms for its waiting entries on one thread, and the entries queued while a read runs
  share the next one: a bar on which a pool run submits fifty entries costs one or two exchangeInfo answers (about
  1.5 MB each through the run's egress proxy) instead of fifty threads and fifty answers. Each entry is still admitted
  only on a read begun after it was submitted (#4266).
