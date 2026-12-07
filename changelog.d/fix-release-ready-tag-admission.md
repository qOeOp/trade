- `release-ready` decides the newest version's commit on every run, whichever callback woke it: a newer main build's
  callbacks, or a non-push run's (CodeQL's schedule, a runtime-image dispatch), that replaced the release workflow's
  dispatch in the one pending slot no longer leave a version whose checks passed off `deploy-ready` until a manual
  dispatch (#4900).
