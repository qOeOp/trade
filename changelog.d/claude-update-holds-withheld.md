- Deploy (fix): `deploy/update.sh` holds, as the release host does, while the channel withholds the version the
  workstation runs; it moved back to the version before (#4935). `--revision` still names a version, and a pending
  data generation cutover still goes on.
