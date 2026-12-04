- A Paper pool run's held-sides timeline (time in market, the equity chart's side track) splits the fills by contract
  once instead of rescanning every fill per contract: 100 contracts and 20,000 fills take about 4 ms instead of 12 ms (#4277).
