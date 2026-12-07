- `paper seal` and `paper stop` read the funding settlements Binance published for a run before they take the Paper
  lifecycle lock, and the capture under the lock reuses those answers, so a long multi-contract seal no longer holds
  the lock through its MARK requests; the sealed files are the same. `paper stop` writes the run's STOP file even when
  its runner had already ended, so the run is not resumed between the stop and the seal (#4787)
