# Research ledger

The research ledger is a Dolt database: `schema.sql`, its generation `ledger.db.SCHEMA_VERSION`. Paper's runs are not
research: they live in a separate `paper` database (`paper.sql`) that is never published. What each table holds is on the
site's database page ([`docs/rd/design-ledger.zh.mdx`](../docs/rd/design-ledger.zh.mdx)); each command's options, writes and refusals are in its `--help`.

## Profiles

A command finds a ledger or market by its profile, a file: `--ledger` and `--market` take a path, or a name in
the profile directory (`~/.local/share/trade/ledgers`, or `TRADE_LEDGER_HOME`). The default is the active one. A profile says what it
`holds` (research, paper or market) and its lifecycle `kind` (active, isolated, temporary; null for a reader's).

The active research ledger takes writes only from the service image, through the Atelier research tools. A checkout's are refused
(`LEDGER_WRITE_OUTSIDE_IMAGE`): it writes to a ledger from `ledger temp`, a throwaway service and database under the
temporary root. Stop it with `ledger service stop` before deleting its directory. The Dolt integration tests start such services themselves
(`tests/ledger/dolt.py`), with the Dolt 2.7.2 binary in `RESEARCH_DOLT_BINARY` or on PATH, and skip without it.

## Publishing

Commands that change the ledger only commit locally. The deployment's ledger service publishes what the DoltHub copy lacks every 5
minutes and retries a failed publish the same way; `ledger publish` publishes at once. The page's status bar names a
copy still behind after 15 minutes. A first `--remote` that fails is not kept, so a mistyped repository can be
corrected; once it has taken the ledger it stays.

## Reading a run again

Native tables are a cache; what a replay cannot give back is in the ledger. Read a kept directory with `replay report
--trial-id N --directory DIR`: every report file must match the run's sealed capture. After a cache loss,
`replay reproduce --trial-id N --output DIR` makes it again, and `replay report --trial-id N --reproduction DIR
--reproduction-trial M` reads it, `M` being the new explore execution. That is no new economic result or
review. A precheck that failed, did not finish or left no usable fingerprint keeps its original reports; a later success never replaces them.

## Another generation

Code reads only a ledger of its own schema generation (`SCHEMA_MISMATCH`). A release that starts a new line archives the old
ledger and makes the new one itself ([Updating](../deploy/README.md#updating)). A new ledger does not erase
earlier research exposure or carry over an old line's qualification; continuing across ledgers needs an explicit handoff before
research resumes.

Rebuilding an active ledger by hand needs the user's authority ([`AGENTS.md`](../AGENTS.md)):

1. Stop every session that uses it. With the code of the old generation, sync its backup with `ledger export`; then
   move its profile file and its backup directory (the whole history, readable by Dolt) into an archive outside the checkout.
2. Drop the database as the service administrator.
3. Run `ledger init` with the same name and `RESEARCH_DOLT_BINARY` pointing at Dolt 2.7.2, then `ledger export` and `ledger review`.
