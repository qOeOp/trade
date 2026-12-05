- IDE: a page served without Live stops asking `/api/live` every 15 s, and the Live launch page stops re-reading the
  selected candidate every 30 s, once the server answers `LIVE_NOT_CONFIGURED`, a fixed answer of how the IDE was
  started; reloading the page asks again (#4119).
