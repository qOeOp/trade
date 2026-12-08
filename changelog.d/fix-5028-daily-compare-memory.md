- Market (fix): an export reads with no more processes than the CPUs its container may use (its cgroup's CPU quota),
  at most four as before. Each process keeps about 0.5 GiB after reading a bar file, so Live's daily comparison
  container (one CPU, 2 GiB) was killed on a 209-contract pool; measured, its peak falls from 3064 to 1502 MiB on an
  8-day segment (#5028). A workstation's export keeps its four.
