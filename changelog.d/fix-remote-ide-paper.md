- Paper (fix): a sealed run's stream derives its readings once per controller (the last eight sealed runs are kept)
  and later streams of it parse only the lines they send, as a running run's do, instead of every contract's bars
  again: on the release host's 0.75 CPU a 209-contract run's stream took 97 s at each page load and coin switch (#4910).
- IDE (fix): the Runs page draws a run that continues earlier ones once its own readings arrive, and its chain's
  earlier runs join it when they are read, instead of a skeleton until all are; a failed read of an earlier run is
  asked again 15 s later rather than never (#4910).
- IDE (fix): the Paper toolbar's elapsed time is the shown run's own, not counted from its chain's first run (#4912).
- IDE (fix): an execution-plane page asks for no Agent or Market service (no `/api/agent/health` or
  `/api/overview/health` 404s), shows no "Locate in graph", and says in Details that a version's research record is
  read in the workstation IDE. Its desktop opens the run the address names (a phone's Copy link), else the newest
  paper run still going, else asks for a version or run in the toolbar (#4913).
- IDE (fix): a paper run opens on the contract its listing says it holds rather than its first one and then the held
  one, and its own journal is read only by the stream the page follows, not a second time for the chart's stretches:
  opening a continued pool run asked for 8 streams, 5 of them dropped at once; now one per run of its chain (#4910).
