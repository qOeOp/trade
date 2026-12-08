- `paper compare --preliminary` reads the periods the run's source declares in WARMUP on the run's image, with the image's
  own loader, as its replay reads them, and fetches the klines of each from public REST past the market's last. A period
  declared with no history, which the run's warm-up record does not hold, now has its klines too, as the replay
  streams them (#5128).
