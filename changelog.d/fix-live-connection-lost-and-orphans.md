- Live (fix): a socket's second and later outages of a minute or more send `connection_lost` again; only its
  first one did, because a reconnect never cleared the earlier notice.
- Live (fix): the periodic venue comparison reads a run's orders for the orphan check only after a missing bar
  with no position open, and then only the unclosed ones, instead of every order the run ever sent, every 300 s.
