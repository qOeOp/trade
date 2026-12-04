- Live: a native cache that never becomes ready is refused `LIVE_CACHE_UNAVAILABLE`, as its text says, instead of
  `LIVE_CACHE_HEALTH` ("native persistence is unavailable ...; execution remains unresolved") from the cleanup that
  stops the child (#4218).
