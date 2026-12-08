- Release (fix): a Paper controller rollback holds the lifecycle lock with the previous controller's image, not the
  failed candidate's: a candidate image that could not run the barrier left the Paper API frozen and the release
  journal open at every tick. After a generation cutover the candidate's image still holds it, as the previous one
  cannot read the new ledger (#5011).
