- Profiles (fix): a command that names no market refuses `LEDGER_UNKNOWN` when the profile directory holds more than
  one active market profile instead of taking the first by name, and `ledger init`/`market init` refuse
  `PROFILE_EXISTS` over a dangling link of the profile's name (#4965).
