- Deploy (feature): a release tick that fails without sending its own notice (a 75-minute timeout, a kill, or a
  failure at the launcher, lock or env file) sends one Telegram notice through `trade-release-failed.service`, the
  tick unit's `OnFailure=`; the tick unit now wants Docker instead of requiring it, so a Docker that does not start
  fails the tick and is noticed. Reinstall the units after this version is routed (`install-release.sh control`).
