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
temporary root. Stop it with `ledger service stop` before deleting its directory, and not while a replay writes to it: the
finished replay is then unsealed, and only `python -m replay.watchdog --left LEDGER WORKDIR` seals it, as interrupted, once the
service runs again. The Dolt integration tests start such services themselves
(`tests/ledger/dolt.py`), with the Dolt 2.7.2 binary in `RESEARCH_DOLT_BINARY` or on PATH, and skip without it.

## Publishing

Commands that change the ledger only commit locally. The deployment's ledger service publishes what the DoltHub copy lacks every 5
minutes and retries a failed publish the same way; `ledger publish` publishes at once. The page's status bar names a
copy still behind after 15 minutes. A first `--remote` that fails is not kept, so a mistyped repository can be
corrected; once it has taken the ledger it stays. Only this ledger's service may write the copy: a commit there that the
ledger lacks is another writer's, found at the next round and refused as `PUBLISH_REJECTED` (in the service's log; the page
shows it once the ledger has a newer commit itself).

## Back from the local backup

The service copies the research ledger to `<backups>/research/backup` every 5 minutes (`$TRADE_DATA/dolt-backups` under
compose), whole history included. That copy brings back a ledger whose data directory was damaged or deleted. It undoes no
mistaken write, which it holds too within 5 minutes, and it lies on the same disk unless a second location is named. A ledger published
on DoltHub starts again from there instead: a local backup behind it would be refused as `PUBLISH_REJECTED`.

Putting it back replaces the active ledger, so it needs the user's authority ([`AGENTS.md`](../AGENTS.md)). The accounts and
passwords are not in it and stay valid. With `D` the deployment's data directory, from the checkout or bundle that runs it:

1. Stop every session that uses the ledger, then the service: `docker compose -p trade-ide stop ledger`.
2. Move the damaged database aside (where there is one) and restore the backup in its place:

   ```sh
   docker compose --env-file "$D/deploy/.env" -f deploy/compose.yaml run --rm --no-deps --entrypoint sh ledger -c "
     set -e; cd /var/lib/trade-dolt
     [ ! -e research ] || mv research '$D/dolt-backups/research-before-restore'
     DOLT_ROOT_PATH='$D/dolt/home' dolt backup restore 'file://$D/dolt-backups/research/backup' research"
   ```

3. Start it, `docker compose -p trade-ide start ledger`, and check it with `ledger review`. Delete
   `research-before-restore` only once the user has seen that nothing is missing.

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
