- Live: `live web-command` no longer offers `--action resolve`, which no control handled (it was always refused
  `LIVE_CONFIG`); the never-raised `LIVE_CREDENTIAL_CONFLICT` code and repeated in-lock checks are removed (#3980).
