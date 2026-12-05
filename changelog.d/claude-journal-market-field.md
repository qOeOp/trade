- A data generation cutover journal whose `market` value this version does not write is refused as not in the
  control's format: on the release host anything but `running` or `stopped` (which used to leave market import
  stopped without a word), on a workstation anything but `market.json`'s text or none (#4180).
