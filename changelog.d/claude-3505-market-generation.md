- Breaking (market): the universe rule is `usdt-perp-listed30d-v2`, and a version line's cutover builds the market
  directory anew when its members were recorded under another rule. The upgrade to 0.6.0 moves the whole market
  directory (bars, funding, terms, members, metrics, aggTrades, quotes; its lock stays) into the generation's archive,
  next to the old ledger, and market import rebuilds it from `TRADE_MARKET_ARGS`: from 2020-01 it then holds the coins
  that traded under NU, ANT and MDT before Binance gave those symbols to equities, and member months computed on
  that. Until the rebuild reaches a month, Paper and replays refuse windows in it. The release workflow refuses a
  version that changes `universe.RULE` without raising the line (#3505).
