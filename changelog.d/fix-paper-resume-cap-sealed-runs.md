- Paper (fix): `paper resume`'s per-source limit of three recovery launches an hour counts a sealed run's launches
  from its stored `launches.jsonl`; sealing removes the run's directory, so a source's earlier sealed run counted
  none and a crash-looping source could be resumed again within the hour (#5013).
