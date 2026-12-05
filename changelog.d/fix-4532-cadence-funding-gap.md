- Paper and Live give the source one funding update per settlement after a live feed gap spanning several (#4532).
  The feed's first estimate after the gap carries only the latest settlement's rate; each settlement the gap passed
  now reaches `on_funding_rate` (and Paper's journal) with the rate Binance published, as a replay streams them, read
  only when that first estimate comes an hour or more after the settlement named before the gap. One Binance has not
  listed yet keeps the stream's rate.
