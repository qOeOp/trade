- A Paper stop of a run that is already sealed is answered 200 with state `sealed`: the daemon no longer answers 202
  "stopping", starts a background stop that re-seals nothing, or refuses Delete of that run while it runs; the page
  says the run is already sealed (#4170).
