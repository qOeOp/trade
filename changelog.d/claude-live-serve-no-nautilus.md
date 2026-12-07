- Live (change): the Live control (`live serve`) no longer loads Nautilus, at start or when it prepares a launch: the
  drawdown brake's ceiling moved to the control's own module, the universe file reader (`read_universe`) to
  `engine.config`, and the entry limit is read where the runner admits an entry. Measured in the release image, the
  control's import fell from 94 to 31 MiB RSS (#4920). The replay closure's files changed, so the runtime image is
  rebuilt; replays are unchanged.
