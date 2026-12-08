- Release host and workstation (fix): a version whose schema differs from the ledger's waits for the mirror to fetch
  `main` (`wait:generation:<revision>:mirror`) instead of saying it changes the schema within the host's line and
  cannot be deployed; `deploy/update.sh --check` on a ledger that has not published says the check comes once it has,
  instead of refusing (#5018). Whether a schema change needs a new line is judged once the ledger's line is known.
