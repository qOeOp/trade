- `market.daily_returns` (research graph, report compare and review, the IDE) reads only the symbol, price type, open
  time and close columns of the bar files, about a third of their bytes: a year of daily returns read 2.2 GB instead
  of 6.8 GB and took about half the time, with the same result (#4279).
