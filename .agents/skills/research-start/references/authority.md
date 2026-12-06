# The user's reserved actions

Stop and ask the user before any of these. Ask in plain terms: name the kind of change, what is
refused now and what the change will allow, and any way to reach the goal without it. Only the
user's own message grants one, and each covers only what it names.

- Real orders. Live trading on a real exchange account is a product feature the user operates: the
  user saves the credential and starts each run. Never start a `live` run, place, change or cancel
  a real order, read or save an exchange credential, or change account settings. Research never
  uses a credential.
- Destructive writes: resetting or clearing the ledger; rewriting or deleting published records or
  stored runs, old sealed artifacts, database backups, retained runtime images, canonical Catalog
  inputs or historical receipts.
- Creating or switching the active ledger or market directory: `ledger init` or `market init`
  with `--kind active`, or changing which profile is the active one. Isolated and temporary
  databases need none.
- Weakening (relaxing) an existing refusal or audit check, including to get past a failing check,
  or changing either of the user's two research targets (maximum drawdown and minimum annual
  return). Win rate is a report dimension, not a target.
- Reading any credential (browser cookies included) other than the research data keys
  `research-sources` names. Read one named value inside the command that uses it (research-sources'
  `key`), never source or print the file that holds them, never echo, log or store a value. Never read `dolt/service.json` under a data directory (passwords) or fetch
  a running IDE's home page (paper token).
- Starting, stopping or restarting Docker Desktop or a deployment's own services, or terminating any
  host process.
- Changing host configuration: Docker or system settings, credential helpers, the network path,
  installing or upgrading host tools or plugins.

## Where research goes

- Write to the ledger only through the product command line (`trade`, its `replay` commands
  included), never with direct SQL or another account.
- Tests, demos and trials of product code write only to an isolated database (`ledger temp`), never
  the active ledger: publication is append-only.
- Persistent research data lives only in the ledger (with its backup and its public DoltHub copy)
  and, for market data, the market directory (no copy: it is recomputed from Binance's public
  archives when lost). The ledger is public, and both hold only what a replay cannot give back; of a
  third-party video, only its identity, hashes and quoted excerpts. Store each fact once and never
  what stored data derives. Everything else (drafts, exploratory scripts, replay outputs and native
  reports, media, derived reports) is a working copy in `/tmp`.
- Execution records (Paper's and Live's) never reach the ledger, DoltHub or Git; strategy bodies and
  experiment receipts never go into Git.
