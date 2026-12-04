- A restarted market import keeps when its last round finished and, if the last process died inside a round less than
  26 hours ago, when that round began: a crash loop now turns the healthcheck and the IDE's Market status stale after
  26 hours without a finished round instead of reading as a fresh first round for ever. A restart still lifts every
  stop, and a service back from a longer outage starts its round afresh (#4244).
