- Live follows its submitted orders each second from Nautilus' in-flight index instead of building every order the run
  ever sent: with 10,000 orders in the cache the check took 7.2 ms a second and now takes 0.003 ms, and its time no
  longer grows with a run's history. What it journals is unchanged (#4269).
