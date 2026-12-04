- The Paper daemon's runs listing no longer grows in memory and CPU with a run's age (#4268). It kept every `metrics`
  journal line, which no reading uses, and every bar or kline event whose other half never came (all bars while the
  side connection was down), and derived each running run's readings from its whole journal every 2 s. It now keeps
  neither the metrics nor a close more than an hour behind the newest, and derives the readings again only when the
  journal gained a kept line. On a synthetic 14-day run of 50 contracts with metrics every 5 minutes, a listing poll
  took 372 ms and held 145 MB before, 0 ms (117 ms once per new line) and 15 MB after; the readings are unchanged.
