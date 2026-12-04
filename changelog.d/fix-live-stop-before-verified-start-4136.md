- A Live run's STOP or lapsed duration seen after arming but before its connected start is verified (Stop pressed right
  after Start, or a start again after a release or restart that outlasted the duration) no longer ends a run that sent
  nothing `unresolved`: the start builds no source if it had not yet, verifies the connected account read and ends
  through the STOP path, `clean_stop` when the account is flat (#4136).
