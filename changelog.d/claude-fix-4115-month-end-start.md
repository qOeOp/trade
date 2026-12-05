- `paper start` judges the universe from its own clock reading to the runner's input start (at most 150 s later), as
  the runner does: a start in a month's last minutes used to pass and then be refused `PAPER_NOT_IN_UNIVERSE` by its
  own runner after the run was declared; it is now refused before anything is written (`PAPER_NOT_IN_UNIVERSE`, or
  `UNIVERSE_NOT_COVERING_WINDOW` while the market does not hold the next month) (#4115).
