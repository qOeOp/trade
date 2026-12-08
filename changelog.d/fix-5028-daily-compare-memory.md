- Market (fix): an export reads with no more processes than the CPUs its container may use (its cgroup's CPU quota),
  at most four as before. Each process keeps about 0.5 GiB after reading a bar file, so Live's daily comparison
  container (one CPU, 2 GiB) was killed on a 209-contract pool; a workstation's export keeps its four (#5028).
- Live (fix): the daily comparison container's memory limit grows with its oldest run's age
  (`runtime.container.compare_child_mib`, measured: 951 MiB at 8 days, 1149 MiB at 30, about 9 MiB a day), and when
  the host cannot give that much no container starts: each run's day fails `LIVE_COMPARE_MEMORY` instead of being
  killed. Live runner containers carry a `trade.live.since` label, from which Paper's admission reserves the same
  limit (a runner without it counts a year old) (#5028).
