- CodeQL code scanning runs as the `CodeQL` workflow instead of default setup, with the same languages, default query
  suite and weekly schedule. A newer push to main no longer cancels an earlier commit's scan, which had left that
  commit unreleasable: release-ready admits a commit only when every check of it passed (#4542).
