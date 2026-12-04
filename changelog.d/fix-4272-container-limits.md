- Deployment containers cannot swap or exhaust the host's PIDs: `docker-api` gets a 128 MiB memory limit with no swap
  and a 128-PID cap, the remote `oauth2`, `edge`, `ide-router` and `paper-router` no longer default to twice their
  memory in swap, and the release host's Web, Agent, Paper and Live containers and their helpers are created with
  `--pids-limit 512`. A host takes them at its next release (#4272).
