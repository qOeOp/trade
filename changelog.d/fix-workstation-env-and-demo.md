- Workstation (fix): `deploy/update.sh`, `python3 -m deploy.images --env` and `python3 -m deploy.live_demo` read
  `deploy/.env` as Compose reads it: an `export ` prefix and an unquoted value's ` #` comment are dropped, and an
  image pin written as `export KEY=...` is replaced instead of left beside the new line (#5019).
- Live Demo (fix): `live_demo up` removes the running control before it rewrites the control's snapshot, so a retry
  after an interrupted update no longer keeps a control that refuses every effect against the new snapshot (#5020).
