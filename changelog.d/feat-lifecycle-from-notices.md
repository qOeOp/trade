- Breaking: `market lifecycle` builds the lifecycle bundle itself from Binance's official announcements: it takes
  announcement codes (`--notice-code`), rereads every announcement of the newest earlier lifecycle bundle, matches
  them against the halts of the market day's stored trades and sets every PRE_CLOSE, CLOSE and relaunch clock by fixed
  rules (`market/notices.py`); a contract whose clocks the notices do not give is reported `uncovered` and left out.
  `--check` builds and validates without writing. `--manifest` and `--notice` are removed: no lifecycle clock is
  written by hand.
