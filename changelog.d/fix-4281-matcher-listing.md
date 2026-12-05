- The reproduction matcher behind research graph, research state and line counts reads trial captures as listings and
  no longer loads captured files it does not use: two trials with a 2 MiB log each read 4,196,242 bytes, now 1,610.
  A corrupt stored file a match does not use is no longer refused there; a command that reads that capture's content
  still refuses it (#4281).
