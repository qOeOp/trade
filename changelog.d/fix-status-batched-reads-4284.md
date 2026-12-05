- `research state --full` reads the runs its judgments name together, each once, instead of loading each run twice
  for every judgment that names it; its runs behind the current image read the trials they compare in one batch
  instead of several reads per explore; and `research status` reads every validation registration's witness in two
  queries. The output is unchanged; on a temp ledger of 12 runs named by 24 judgments with 36 explores on a new image,
  `research state --full` went from 2,573 queries and 96 run loads to 279 queries and none (#4284).
