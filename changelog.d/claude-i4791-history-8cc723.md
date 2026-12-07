- Replay (fix): SIGTERM on `line history` now stops its running stages and removes its shared `/tmp` exports as
  SIGINT does, and an interrupted runtime probe (`runtime-probe-*`, `runtime-layout-*`) is killed by name, not left
  running (#4791).
- Replay (fix): `line history` reads each research run's coverage receipt once, not twice per segment, and
  `line close` / `line history` plan the test with one trial query and one coverage computation per distinct
  selection and required data; the plan is unchanged (#4793).
