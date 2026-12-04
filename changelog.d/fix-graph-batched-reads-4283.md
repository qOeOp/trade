- `line list --readings` (and the IDE's readings) reads each line's own research trials instead of every research
  trial in the ledger once per line with a recommendation, and the research graph reads each grid registration once
  instead of once per version in its grid. The output is unchanged; on a temp ledger of 12 runs and 5 lines with a
  recommendation, the readings read 214 rows instead of 262 and the graph 15 registrations instead of 24 (#4283).
