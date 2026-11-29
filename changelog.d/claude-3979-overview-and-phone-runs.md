- Market overview: a request whose target does not parse as a URL (such as `//[x`) is answered 400 instead of
  ending the overview service (#3979).
- IDE: a desktop link to a paper run opens the Runs page over the page remembered; on a phone the run's link stays
  in the address. A phone shows a Paper service that never answered as not connected, not as having no runs, and a
  run's page says so instead of loading forever. A sealed paper run's phone page takes its start, stop, drawdown and
  starting balance from the seal (#3979).
