- Runtime (change): Paper's and Live's side of the warm-up (the prime, the read at T and its wait, the first live
  minute's check, the warm-up log and the REST read threads) moved from `engine/history.py` to the new
  `engine/warmup_venue.py`, the contract-terms checks from `engine/config.py` to the new `engine/contract_terms.py`,
  and the cache reports Paper and Live write to `engine/realtime.py`; `engine/warmup_log.py` left the replay image.
  A Paper or Live fix there no longer rebuilds the replay image or moves research's runtime identity. This change
  rebuilds it once; replays are unchanged (#4921).
