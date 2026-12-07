- `release-ready` decides the newest version's commit on every run, whichever main commit's callback woke it: a
  newer main build's callbacks that replaced the release workflow's dispatch in the one pending slot no longer leave
  a version whose checks passed off `deploy-ready` until a manual dispatch (#4900).
