- A Live STOP, a source failure or the lapsed duration seen after SIGTERM, while the interruption still waits for its
  working entries' cancels (up to 30 seconds), now ends the run through the STOP path, which closes its positions.
  The run used to exit as interrupted with the positions left open, and read `unresolved` (#4100).
