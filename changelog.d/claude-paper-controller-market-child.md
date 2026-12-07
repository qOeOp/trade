- Paper (change): the Paper controller (`paper serve`) no longer reads the market itself. A page's start defaults
  come from the new `paper defaults` command, and a running run's month files from the new `paper months` command.
  The controller runs either in a child, and runs `paper months` only once the market directory has a month the run
  lacks. So the controller never loads pyarrow, numpy or pandas. Measured in the release image: 39 MiB RSS instead
  of 205 after its months pass, and 267 MiB instead of 435 after a page's concurrent requests.
