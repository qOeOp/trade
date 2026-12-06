- The quote import refuses a day with `INCREMENT_TOO_COARSE` when a buyer-taker trade crosses a stale bid at a price no
  more than one price increment (the contract's newest), where the rule would have pushed the bid to zero or below; it
  used to fail later as a generic `CHECK_FAILED` when the file was written, or carry the bad bid silently out of the
  month before. No stored price is near this case, and every stored quote file derives byte-identically (#4685).
