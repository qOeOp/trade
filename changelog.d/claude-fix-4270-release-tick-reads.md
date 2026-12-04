- A settled release tick that releases nothing reads the `deploy-ready` channel once instead of five times, and the
  settled and drift checks reuse the compose services and definition its follow step already read: per tick 1 git
  fetch (was 5), 2 `docker compose config` (was 4) and 7 container inspections (was 21). The decisions and notices
  are unchanged; a release's preparation still reads the channel again before it commits (#4270).
