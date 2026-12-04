- A restarted market import keeps the status the last process left: a round it never finished keeps its start time,
  so a crash loop turns the healthcheck and the IDE's Market status stale after 26 hours instead of reporting a fresh
  first round for ever (#4244).
