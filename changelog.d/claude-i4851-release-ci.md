- The `release-ready` and `release` workflows retry a GitHub API request that fails with a transient server error,
  and `release-ready` starts a runner only for a workflow callback it can act on.
