- Paper: a stop is acknowledged at once even while another run is being stopped or sealed. Its request used to wait
  for the Paper lifecycle lock, which another run's stop holds for up to about a minute and a half plus its seal, and
  failed after two minutes. On the page, every way to stop a run (the run's Stop, its menu, the version's menu and ▶/■,
  the command palette) shows Stopping… from the click and sends no second stop; Delete shows Deleting…, and Live's
  Request stop… is off and says Stopping… once Live has recorded the stop.
