- The Live control's notification settings (save the Telegram token, send a test, remove) pass the release admission
  first: a standby or retired control refuses them with `LIVE_RELEASE_UNAVAILABLE` (HTTP 503) and leaves
  `LIVE_ROOT/notify` unchanged, as it refuses every other write; it used to change them (#4236).
