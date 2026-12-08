- Market (fix): an export reads with no more processes than the CPUs its container may use (its cgroup's CPU quota),
  at most four as before. Each process keeps about 0.5 GiB after reading a bar file, so Live's daily comparison
  container (one CPU, 2 GiB) was killed on a 209-contract pool; a workstation's export keeps its four (#5028).
- Live (fix): the daily comparison container's memory limit grows with the span it replays, from the earliest
  warm-up of a trading start reaching into the week (`runtime.container.compare_child_mib`; measured: 951 MiB at 8
  days, 1149 MiB at 30, about 9 MiB a day). When the host cannot give that much, no container starts: each run's day
  fails `LIVE_COMPARE_MEMORY` instead of being killed. Live runner containers carry `trade.live.since` and
  `trade.live.created` labels, from which Paper's admission reserves the same limit (a runner without them counts a
  year) (#5028).
