- After a missing bar a flat Live run's source no longer sees bars while an order of the run is still open (an entry
  whose cancel is pending, or a reduce-only order left at Binance). An entry it decided on such a bar was refused
  `LIVE_CONNECTION_UNVERIFIED` and ended the run; a flat source now decides on nothing until the next start warms it
  up again, as when nothing is open (#4099).
