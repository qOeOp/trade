- Paper: a long-running run's chart loads again. A stream no longer parses the kline events and the other contracts'
  bars it never sends. Its first batch now arrives in parts as the journal is read, the first after about a second's
  read, instead of after the whole journal. On a two-day, ~200-contract pool run the whole journal took more than a
  minute (#4609).
