- `paper compare` and `live compare` keep a run's bars and kline events in compressed pieces on disk and compare one
  contract at a time, reading its archived minutes when they reach it: a 209-contract, three-day comparison peaked at
  1083 MiB and now at 33 MiB, with the same comparison.json (#4783)
