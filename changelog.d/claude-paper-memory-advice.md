- When another Paper run does not fit the paper memory, the IDE offers to stop a run only when stopping every run would
  make room for one, as the Paper daemon's own refusal says. Otherwise it says stopping runs cannot free that much and
  names what can: freeing memory on the host, or raising the paper budget (`TRADE_PAPER_MEMORY`) (#4261).
