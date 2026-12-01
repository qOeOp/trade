- A version line's cutover ends the old generation's Paper runs itself instead of waiting for the owner to stop them:
  once everything else is ready, the release host's tick and the workstation's `deploy/update.sh` stop every run the
  Paper controller has not sealed (working orders cancelled, then sealed with its journal and runner log into the Paper
  database the generation's archive keeps), with one Telegram notice per run on the host, and archive once each is
  sealed. Live still only waits; a patch version still leaves Paper runs alone. While a version of a new line waits for
  its new data generation (for Live too), the "origin history changed elsewhere" notice no longer fires, and while a
  cutover's archive steps have `ledger` and `market-import` stopped, their unhealthy, out-of-memory and restart notices
  wait until the tick that starts them again.
