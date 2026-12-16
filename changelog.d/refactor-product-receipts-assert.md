### Changed

- `seal_capture` asserts, instead of refusing `EXECUTION_IDENTITY`, that the stages and outcome it is given and the
  process record in the working directory are the replay entry's own, and `candidate export` no longer rereads the
  file it has just written: the product writes all of them itself (ceremony audit C4, #PR).
