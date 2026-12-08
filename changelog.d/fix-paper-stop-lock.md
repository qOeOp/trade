- Paper (fix): the controller's stop request (`paper stop --request-only`, up to 900 s on a slow ledger) runs under
  its run's own lock, not the controller's: every other run's start, stop, delete and comparison went on waiting for
  it (#5012). A second stop of the same run still waits for the first's answer.
