- Deploy (fix): the release host's Web no longer mounts the market directory or gets a market profile, and answers
  `/api/market/local` (the Market page's held contracts, which that Web never shows) 409 `RESEARCH_ON_WORKSTATION`
  rather than starting a `market coverage` process; Paper and Live keep their own market mounts (#4931).
