# deploy

`compose.yaml` is the base deployment, the same on a workstation and a server with a native
linux/arm64 or linux/amd64 Docker engine. `.github/workflows/ide-image.yml` builds and exercises
all three images on each native CPU, then publishes a shared platform manifest. The Dockerfile selects
the checksum-pinned Dolt 2.7.2 binary for that architecture; no CPU emulation is used.
Seven services on one Docker engine with no profile named, and mcp with its own docker-api under the `mcp` profile
([The research tools over MCP](#the-research-tools-over-mcp)):

- **ide**: the trade IDE page and the Market page's overview ([`ide/`](../ide/README.md)). Image `ghcr.io/qoeop/trade-ide`. It reads ledger with the
  reader account only, and the market directory through a read-only mount: its profiles (compose configs, `kind` null) name the reader-only
  `service.json` ledger writes into the `atelier-ledger-readers` volume, never ledger's own, so it holds
  no root password, writer account or DoltHub key. It writes no volume. It mounts the `atelier-market-import` volume read-only for market-import's
  status file, which its status bar shows. Published on 127.0.0.1:8765.
- **ledger**: the Dolt service of the research ledger, run by `ledger service run`. Image
  `ghcr.io/qoeop/trade-service`. Published on 127.0.0.1:13330, where the host's command line reaches it.
  On first start, with empty directories, it clones the ledger from a DoltHub repository, or, when that repository
  is empty, makes a new ledger and publishes it there (First start, below). Everything the ledger records, complete
  strategy source included, is public in that repository, and its history cannot be withdrawn. It can instead keep a
  new ledger on this computer only, published nowhere. Every start
  also writes a reader-only `service.json` (the port and the reader accounts, no root password or
  writer) into the `atelier-ledger-readers` volume, for a container that only reads, Paper's accounts into the
  `atelier-paper-controller` volume and the research ledger's writer and reader, for mcp alone, into the
  `atelier-ledger-researchers` volume. Its memory is capped at
  `TRADE_LEDGER_MEMORY` when `.env` names it; else the setup container sizes the cap from the Docker engine's memory
  at every install and update (`setup.py` `limits`, written to `.env` as `TRADE_SIZED_LEDGER_MEMORY`): a quarter of
  it, at least 2 GiB. mcp's cap (`TRADE_MCP_MEMORY`) is a quarter too, at least 4 GiB, and market-import's
  (`TRADE_MARKET_IMPORT_MEMORY`) an eighth, at least 3 GiB. Composed by hand, with neither variable, they are `4g`,
  `4g` and `3g`, what an engine of 16 GiB gets.
- **market-import**: the unattended import of Binance data (`market follow`; `market/README.md`,
  "Unattended upkeep"): the bars of every eligible contract (or only those `--bar-symbols` names) daily, their premium index and index price daily and for every stored month,
  open interest and long/short ratios daily and aggTrades monthly for the contracts its `--symbols` name, each from its own first month or day, and
  the open interest and ratios of any other contract a manual import added, from its last day (with
  `--metrics-pool`, also of each month's universe members and the contracts not yet members, from `--metrics-from`). The
  range is the one mcp's `market_follow` tool last wrote to `$TRADE_DATA/market-scope/scope.json` (mounted read-only;
  each change starts a round within a minute), else `TRADE_MARKET_ARGS` in `.env` (below); with neither the service
  waits, healthy, and the rest of the deployment runs. Same image. It is the only
  writer of the market directory `$TRADE_DATA/market`, mounted read-write. Its market profile is the
  compose config `market`, mounted at `/run/trade/market-import.json`. It reaches `data.binance.vision` and `fapi.binance.com` for bars. Its archive cache
  (only what a later import still reads: each archive is dropped once the market holds its data) and status file stay in the `atelier-market-import` volume.
  `docker compose -p atelier ps market-import` shows unhealthy while anything is stopped or lagging, and
  `docker compose -p atelier logs market-import` gives each round; restarting it retries what stopped. Its memory is capped at
  `TRADE_MARKET_IMPORT_MEMORY` (sized like ledger's, above; its least, `3g`, is sized from the code in `compose.yaml`, not measured at its peak).
- **paper**: the paper daemon behind the Paper panel. Same image; reached only by ide. It writes its runs into
  the `paper` database (`ledger/paper.sql`), which ledger makes beside the research ledger at a start that lacks
  it; that database is never published, and the research ledger holds no Paper record. It reads candidates and
  their last replays from the research ledger with the reader account. Its accounts and profiles are what ledger
  writes at every start into the `atelier-paper-controller` volume (`--controllers`): the Paper database's writer
  and reader and the research reader, never the root password, the research writer or the DoltHub key. Its market profile
  is the compose config `market`: membership, stored bars and a comparison's replay inputs from
  the market directory, mounted read-only. On Docker Desktop the market exports of its comparisons and recovery checks lie
  in the container's own file system (`TRADE_EXPORTS`), not in the shared folder: while one runs, Docker's disk
  holds about 14 MiB a contract for a run of days and 19 at 64 days (measured on five large ones), and as much again in
  its inputs volume.
- **docker-api**: the only way to Docker, for paper. It allows exactly the calls paper makes, and of containers
  only those `runtime/container.py` builds ([`docker-api/`](docker-api/), image `ghcr.io/qoeop/trade-docker-api`).
  `docker-api-mcp`, a second instance of the same image in research mode (`--research`), is mcp's: replay stages and
  image probes only, without a network, mounting from `$TRADE_DATA/mcp-tmp` alone; it runs with mcp's profile.
  Both also admit a replay's inputs volume (`trade-inputs-*`, `runtime/inputs.py`): on Docker Desktop an export is
  copied once into one through a `-fill` container that is created and never started (its one mount, the volume, is
  writable at `/reports`; `docker cp` writes it), a `runtime-inputs-*` keeper, never started either, mounts it read-only
  for as long as the export stays what it is, and the identity probe and stages mount it read-only, since a container reading its export
  through the VirtioFS bind mount takes about twice as long (#5907). The name's `<owner>` part is a hash of the
  creating process's temporary root, so each instance admits only volumes of its own roots. No other volume, and no start of a fill container
  or of any container that would write such a volume, passes.
- **live**: the Live control (`live serve`) in its research-only form: for a remote host's Live, it reads candidates and
  their evidence, replays at a wallet, the closing history test and Paper reconciliation, which the IDE asks for through
  its socket. Once an hour from 00:30 UTC it also reads over SSH what the Live runs of each registered machine that only executes wrote and replays their
  latest whole day on this computer's market, as a host's own Live control does (`live/remote.py`): the run's page shows the
  result, and the copies lie in `live-admission/root/remote/` until a run is over and its last day compared; a last day that
  failed is tried again once a day for a week. A run too long for that limit (about a month from its start), or a machine that could not be read, shows there as the day's failure with its code. It holds no exchange key and takes no account action. Same image; its memory is capped at 2 GiB. On Docker
  Desktop its replays' market exports lie in its own volume (`TRADE_EXPORTS`), not in the shared folder, and the stages
  read a copy in an inputs volume: about 25 GiB of Docker's disk for two years of the whole pool, given back when the replay ends, or, after a killed one, by the next start and the next replay of the same kind (#6550).
- **docker-api-live**: live's only way to Docker, a third instance with docker-api's rules, mounting from
  `$TRADE_DATA/live-admission` and the inputs volumes of live's replays alone.

The design is in [`docs/plans/paper-compose-deployment.zh.md`](../docs/plans/paper-compose-deployment.zh.md)
and [`docs/plans/ledger-compose-service.zh.md`](../docs/plans/ledger-compose-service.zh.md); the market import's
rules are in [`market/README.md`](../market/README.md) ("Unattended upkeep"). The
host directories are mounted at their own paths. The env file `$TRADE_DATA/deploy/.env` (`.env` below), where the setup
container keeps it too, names them and the user the services run as:

```bash
D="$HOME/.local/share/trade"; mkdir -p "$D/deploy" "$D/dolt/paper" "$D/ledgers" "$D/dolt-backups" "$D/dolthub" "$D/market" "$D/market-scope" "$D/paper-tmp" \
  "$D/workspace" "$D/mcp-tmp" "$D/remote" "$D/live-admission" "$D/notice-requests" "$D/notices"   # one missing, Docker on Linux makes as root's
printf 'TRADE_UID=%s\nTRADE_GID=%s\nTRADE_DATA=%s\nTRADE_MARKET_ARGS="%s"\n' "$(id -u)" "$(id -g)" \
  "$D" "--bars-from 2020-01" > "$D/deploy/.env"
uv run --frozen python -m deploy.images --env "$D/deploy/.env"   # names the images: see Image versions
docker compose --env-file "$D/deploy/.env" -f deploy/compose.yaml up -d   # waits for the first start: open http://127.0.0.1:8765/
```

Not over a deployment composed by hand before 0.10: its project was `trade-ide`, so `up -d` would start a second one
beside it on the same directories, two market imports among them. Nothing moves such a deployment: keep it on its version,
or, once you need neither what its ledger alone holds nor its Paper records (the same volume, never published), stop its
Paper runs, wait until they are sealed, run `docker compose -p trade-ide down --volumes` and start in a new data directory.

CI runs these steps from an empty host to one replay on each image build ([`.github/scripts/fresh-install.sh`](../.github/scripts/fresh-install.sh),
which says what it does differently).

### First start

`up -d` stays waiting on the ledger until its first start is done. The page at <http://127.0.0.1:8765/> asks for
the two things it lacks: a DoltHub repository (an empty one starts a new ledger, one holding a ledger continues it) and
a key on your DoltHub account. **Keep it on this computer** needs neither: the ledger is new, has no remote and is never
published, and the service backs it up every 5 minutes to `$D/dolt-backups/research/backup` instead, on this same
disk (it brings back a damaged ledger, not a lost disk or a mistaken write: [the way back](../ledger/README.md#back-from-the-local-backup)). `TRADE_RESEARCH_ORIGIN=local` in `.env` makes the same choice without
the page. An update names it in `.env` once (`TRADE_RESEARCH_ORIGIN=local`), publishes nothing, and when a version
starts a new line keeps every archive of the earlier lines' ledgers (Updating, below), but for their market data. The ledger service makes that key in the empty `$D/dolthub` and shows its public half;
the private half never leaves the service. Pressing **Set up public ledger** publishes a new ledger at once. `up -d`
then finishes by itself. If you interrupted it, or it gave up after 6 hours, the services it had started keep waiting:
finish on the page, then run `up -d` again to start paper.

A ledger kept on this computer can be connected to DoltHub later, while it runs: **Connect DoltHub** in the About
panel (or the address `http://127.0.0.1:8765/?confirm=dolthub`) says what that publishes for good, makes the key in
the empty `$D/dolthub`, and once you have added it to your account and named an empty repository, restarts the ledger
with it (refused while a Paper run is not sealed or a command writes) and publishes the whole ledger. Only the page
does this, and only you press it.

Until then the IDE's status bar says **Your research exists only on this computer**, beside **Add a backup location**:
a second copy of the whole ledger in a directory you name on another disk, synced at once and then every 5 minutes
whenever the disk is there. The directory must exist under `TRADE_BACKUP_MEDIA`, the directory disks are mounted
under (`/Volumes` on macOS), which `.env` names and compose shares with the ledger at the same path; the service never
makes it, so an unplugged disk is never stood in for. While it is unplugged the first backup goes on and the status
bar says when the second one last synced. Naming one, or connecting DoltHub, takes the line away.

One repository holds the ledger: its `main` is always the ledger in use, and the local `main` is pushed as `main`.
A ledger belongs to a version line, `v0.<minor>` before 1.0, `v<major>` from 1.0 (the line is raised exactly when the
previous version's ledger can no longer be used; patch versions keep `main`), named by the tag `line/<line>` on its
first commit. An earlier line's ledger is kept as the branch of that line's name, made when the next line starts
(Updating, below), and never rewritten or deleted after. A first start fetches only `main` into the local `main`, and every publish
pushes `main` (and, the first time, the line's tag). An empty repository starts a new ledger, which its first publish
puts on `main`. To skip the page, name the repository before
`up -d` with
`TRADE_RESEARCH_ORIGIN=https://doltremoteapi.dolthub.com/OWNER/REPOSITORY` in `.env`, and put a copy of a `dolt login`
`~/.dolt` at `$D/dolthub` (`TRADE_DOLTHUB` names another directory). A key directory holding anything is never written.
Later starts read neither. `docker compose -p atelier logs ledger` shows each step and refusal.

The page only reports what pressing again cannot fix. Fix it, run `docker compose -p atelier restart ledger`,
and reload:

- `BOOTSTRAP_REFUSED`: there is no `service.json`, yet the service, data or profile directory holds files. `TRADE_DATA`
  may name the wrong directory, or `service.json` was lost, so look before removing anything. A bootstrap killed
  midway leaves files too. When you are sure no ledger lived there (a published one stays on DoltHub), run
  `docker compose -p atelier down`, empty `$D/dolt` and `$D/ledgers`, run `docker volume rm
  atelier-dolt-data`, and make the directories again. Move `$D/dolt-backups/paper` aside when it
  exists, and keep it: it belongs to the Paper database that went with the volume, and backing the new one up into it
  is refused (`BACKUP_DIVERGED`, only in the ledger service's log). Leave `$D/dolt-backups/earlier-looks.json` where it is:
  it says how often earlier lines' ledgers looked at the market. When the log says that very file is for another line, an
  earlier cutover left it: let the update start this line's ledger (prepare again), which writes the right one. Without a
  ledger to update from, move the file aside; the new ledger then names the lines whose looks it does not count.

The other first-start refusals are in [Troubleshooting](../docs/operator/troubleshooting.md#first-start).

### What the market range costs

`TRADE_MARKET_ARGS` holds the options of `market follow`. It starts downloading 5 minutes after `up`, so change it
first if you want another range; a range an Agent sets with mcp's `market_follow` tool takes its place. The `.env` above imports the bars and funding of every eligible contract since
2020-01, so the monthly universe and the report's equal-weight basket hold every contract the universe rule
describes, delisted ones included. Its first import takes 10 to 15 hours. `--bar-symbols A B C` narrows the bars to a
list for a quick start, and narrows the universe and the basket with it: a list chosen today is the survivors, so
multi-year pool results and the basket then overstate. Any bar import also downloads the minute archives of the 24
reference contracts that find a month's incident minutes (`market/series.py` `REFERENCE`), dropped once read: BTCUSDT
and ETHUSDT for 2026-11 downloaded 81 MB in 36 seconds on 2026-12-22, where every eligible contract's minutes would be
1.56 GB.

Add `--symbols BTCUSDT --metrics-from YYYY-MM-DD --trades-from YYYY-MM` only when a strategy needs
aggTrades, quotes (a quote-execution export infers them from the aggTrades) or open interest. Add `--metrics-pool` for the open interest and long/short ratios of the monthly
pool: each member of the newest month is kept from that month's first day, and a contract that trades before it is a member
from its first traded day. With `--metrics-from` too, every earlier
month's are filled from that day, newest month first, for at most an hour a round: from 2021-12, about 19,300
contract-months, 6.4 GB downloaded and 5.9 GB stored. Measured on one deployment of 30 bar contracts and 3 `--symbols`
contracts, 2026-11-07:

| Part | Stored | Note |
|---|---|---|
| bars and funding | 2.1 GB, up to 30 contracts since 2020-01 | the deployment's `--bar-symbols` list then |
| bars and funding, every eligible contract | about 26 GB, 680 contracts since 2020-01 (about 250 universe members a month) | estimated from the archive listing on 2026-11-21, not yet imported whole; 10 to 15 hours from empty |
| aggTrades | 56 GB, 3 contracts since 2020-01 | 16 to 25 minutes to import a month; about 3 GB of archive downloads a month, dropped once imported |
| quotes | none: inferred from the aggTrades at export | stored until 0.8 (23 GB for the same 3 contracts) |
| ledger volume | 2.09 GB after 2,358 trials | about 0.9 MB a trial |

In memory the services used: ledger 1.4 to 1.8 GiB, ide 0.85 GiB, market-import 0.45 GiB. A Paper run
reserves 512 MiB plus 8 MiB a contract (4 MiB and 6 KiB a kline when its source's `WARMUP` declares over 682 a contract), rounded up to 64 MiB, and 64 MiB for its egress proxy. A new one starts when that
fits the memory the host has available, less what running Paper and Live containers may still grow by, paused runs
take back, a Live comparison takes and a release needs; `TRADE_PAPER_MEMORY` caps the runs' total. Where the host's
memory cannot be read, that cap alone counts, 3.5 GiB unless it is set (`paper/runs.py` `memory_state`). For research on a computer (the remote release host is sized in [remote/README.md](remote/README.md)), the smallest supported machine has 32 GiB of memory (the owner's decision, #6183). That assumes a Docker engine of about 16 GiB, the half Docker Desktop gives its engine by default (Settings, Resources; `docker info` shows it as Total Memory; on Linux the engine has the whole computer). On it the limits of ledger, mcp and market-import are 3.75, 4 and 3 GiB, which beside Docker's own 1 GiB leaves 3.7 GiB: the reservation of a bars exploration of a few contracts (3.1 GiB), with ide and Paper runs uncounted; a larger replay still runs, alone. A larger engine gets larger limits and runs more replays at once. A smaller engine installs too, with a note in setup's `engine` step, but work on it may be killed for memory. No machine that small has been run: on a larger one, the services started and one exploration of one contract passed in containers given those limits, and a replay's admission was read with an injected 16 GiB; market-import's 3 GiB and the ledger's share are not measured at their peaks. That whole range from empty is estimated at 81 GB stored, a few GB of archive cache
while a month imports, and days of importing; it has never been run whole. A pool replay needs far more memory than one over
a few contracts (214 contracts over a year exhausted 48 GB).

The import reaches `data.binance.vision` and `fapi.binance.com`, and a new market cannot start without the latter. Binance
refuses some regions and hosting providers (HTTP 451 or 403), reported as `SOURCE_UNREACHABLE`. Check first:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' https://fapi.binance.com/fapi/v1/time
```

### The host's command line

The host's command line reads the same market directory: the active market profile
(`$TRADE_DATA/ledgers/market.json`) names it as `root` and nothing else, so the host never fetches. Market
writes run in market-import (`docker compose -p atelier exec market-import python -m cli.main market
... --market /run/trade/market-import.json`): the import lock lies in market-import's own volume (`TRADE_LOCKS`), since an
flock on a Docker Desktop bind mount does not exclude another process.

```json
{"name": "market", "holds": "market", "kind": "active", "root": "/Users/me/.local/share/trade/market"}
```

On a new machine the ledger starts first: its bootstrap refuses a profile directory that already holds a
profile, so write `market.json` by hand after ledger is healthy.

The market directory is plain files with no copy. If it is lost, start market-import: it recomputes bars, funding,
members, metrics and aggTrades from the Binance archives over its configured range (costs below; never run
whole), and observes terms anew. Sealed runs stay readable,
reproducible and comparable: the observation time is not part of the input identity, and a contract with bars at an
older market day trades there on its earliest stored terms.

The import does not bring back one lost file while its month's `bar/` file stands, because it goes by the bars' months.
Above all a lost `funding/` file: `market follow` does not notice it and `MONTH_EXISTS` refuses the month, and a replay
then settles nothing for it. Recompute into a new directory and copy the file over, and check that every `bar/` month
has its `funding/` file.

The ledger service, the paper daemon and the market import restart with Docker. A service whose
`service.json` has no socket is run this way: host commands reach it over TCP, and `ledger service stop`
refuses it (`docker compose -p atelier stop ledger`).

### The research tools over MCP

The `mcp` service ([`mcp_service/`](../mcp_service/__init__.py)) serves research commands as MCP tools over
Streamable HTTP, each with its command's own options and its JSON result or refusal: the read-only ones and the
research writes. A command that runs Docker (registration add, source review, replay explore, precheck, run and
reproduce, line history), or reads the market over a line's whole window (research status, runs, graph and
comparison, hypothesis compare), runs as a task: its call answers a task id at once, and `task_status`, `task_result` and
`task_cancel` follow it; tasks live in the service's process only, start in order as Docker's memory holds their stages,
and a stop sends their commands SIGTERM (a replay is then sealed as interrupted). It also serves the research skills from its image (the MCP Skills extension,
and the `skill_read` tool), and declares the oldest entry version it speaks to (`io.github.qoeop/entry`). It is off unless its profile is named, and it has no authentication of its own:
it listens only on the internal `mcp` network, which an Agent's entry container is to join
(docs/plans/product-distribution-20261208.zh.md §4.2), and reaches ledger on `research`, which ide, paper and
market-import do not join. It writes research with the research ledger's writer and reader, which ledger writes at every
start into the `atelier-ledger-researchers` volume (`--researchers`) and only mcp mounts; it never publishes, ledger does.
`$TRADE_DATA/workspace` is the directory it shares with the Agent: every file a tool reads or path it makes must lie in
it (a relative path is taken from it). A write reads a copy the service makes of each file, works in a directory of the
service's own and copies what it made back in, never through a link and never over an existing file. A result over
64 KiB is written to its `outputs/`. Its replays reach Docker through `docker-api-mcp`, which mounts their inputs from
`$TRADE_DATA/mcp-tmp`, mcp's temporary directory (replay working directories; on Docker Engine also the market exports and their cache, which on Docker Desktop lie in the container's own file system, `TRADE_EXPORTS`, #6550: on Docker's disk, measured at 2.5 GiB for one window of 180 days and about 300 contracts, beside its inputs volume). At each
start mcp seals the replays an earlier run left unsealed as interrupted, once the ledger answers, and removes every
directory that run left there (`--sweep-temporary`, `mcp_service/sweep.py`) but hidden ones, sealed replays for 7 days
and the export cache, whose entries go when another exporter made them or after 30 days, and the stage and analysis containers an earlier run of its own left (by their `trade.temporary`
label; while docker-api-mcp does not answer it asks on). mcp has no internet: its `market_lifecycle` asks market-import for Binance's announcements and exchangeInfo in
`$TRADE_DATA/notice-requests`, and market-import fetches them into `$TRADE_DATA/notices`, which mcp
only reads. These directories must exist and belong to `TRADE_UID` (setup and the step above make them):

```bash
mkdir -p "$TRADE_DATA/workspace" "$TRADE_DATA/mcp-tmp" "$TRADE_DATA/notice-requests" "$TRADE_DATA/notices"
docker compose -p atelier --env-file "$TRADE_DATA/deploy/.env" -f "$TRADE_DATA/deploy/current/compose.yaml" --profile mcp \
  up -d --no-deps docker-api-mcp mcp
```

The command works once `current` names a version that has mcp, and its tools reach the ledger once ledger runs a
version that writes mcp's service file (the update to that version recreates it). The setup
container starts mcp and moves it with the other services, and a new data generation stops it with them.

A workstation running Paper must stay awake. In system sleep Docker's VM sleeps too, so every running run misses those
minutes: each journals a `data_gap` per contract, its stops are not watched meanwhile, and nothing backfills the
minutes afterwards (a production Mac lost 4 to 5 hours of a 209-contract pool's bars over one evening, #5291). On
macOS keep it awake while runs run, by the Energy settings for a machine on power or with `caffeinate -s` (on power,
lid open); a lid closed without an external display still sleeps.

### Remote machines

Other machines can run Paper and Live for this workstation over SSH ([Execution over
SSH](remote/README.md#execution-over-ssh)). The page registers them, each under a name of its own; the `paper` service writes
`$TRADE_DATA/remote/<name>/` (the host key, a login key made for this machine alone, and its address), which the IDE mounts
read-only:

1. On the page, open Settings → Remote machines (or Register a machine… in the Paper start) and give a name, the address and
   the SSH port. The page reads the machine's ed25519 host key, has a login key made for it and shows one line to run. Nothing is
   registered yet (`POST /api/paper/machines`).
2. Run that line on the machine from your own administration account. It adds the login key to
   `/etc/trade-exec/authorized_keys` and prints the machine's own fingerprint.
3. Paste what it printed into the page. The machine is registered if that is the key read in step 1, and refused with
   `EXEC_REMOTE_HOST_KEY` otherwise (`POST /api/paper/machines/<name>/confirm`). The page never shows the fingerprint it
   read, so it cannot be copied back instead of checked.

Registering, starting and removing each need the token of the page's own server; there is no command for a script to register
with. After that a Paper start asks where to run: this computer or one of the machines, each with its version and free memory. A
machine that does not answer, runs another version or has no room says so there and cannot be chosen. A Live start asks which
machine: a run on the real account never runs on this computer (the owner, 2026-12-27: 「实盘只走远程」), and a machine runs one
Live run at a time, so one whose Live slot is held is not offered for another while Paper can still go there. Run lists, the toolbar and
the details name the machine of each run.

The IDE sends `/api/exec/remote/<name>/live/*` and `/api/exec/remote/<name>/paper/*` there, and `/api/exec/machines` lists every
machine with what it last said, so one that cannot be reached neither slows nor hides the others. A machine whose host key
changed answers `EXEC_REMOTE_HOST_KEY` before anything is sent: check it on the machine, then remove and register it again.
Nothing is changed in place. Remove… (`POST /api/paper/machines/<name>/remove`) forgets a machine and shows the line that takes its login
key off it; one that still has an unsealed Paper run or a Live run holding its account is kept (`EXEC_MACHINE_BUSY`), and one
that cannot be read goes only when you say so.

Each machine lets one Live run hold its Binance account and knows nothing of the others, so a start on the real account first
reads the other machines: it is refused while one of them holds the real account (`EXEC_ACCOUNT_BUSY`), and one that cannot be
read must be confirmed as not trading.

## Image versions

A deployment runs images by digest, so a pull cannot change what it runs. A tag only finds an image.

- **ide, ledger, paper, market-import**: `TRADE_IDE_IMAGE` and `TRADE_SERVICE_IMAGE` in `.env`, and `TRADE_RUNTIME_IMAGE`
  for paper's new runs: the execution image (`trade-runtime:exec-sha-COMMIT`, engine/README.md, Runtime image).
  Compose refuses to run without them. `deploy/images.py` writes them from a channel branch
  where CI records a commit once every check of it has passed: by default `deploy-ready`, which holds only versions
  and is what the author's host releases ([How a version reaches the host](remote/README.md#how-a-version-reaches-the-host)); with `--channel main`, `main-ready`,
  which holds every checked `main` build (staging). It needs
  Python 3.12 or newer (`python3 -m deploy.images` on a server, always the default channel). It reads public data
  with no credential and pulls nothing.
- **docker-api**: the digest in `compose.yaml`, moved only by a pull request (and on the release host by the release
  of the version that carries it).
- **Replays**: `trade-runtime:main` finds the current replay image, and the ledger records the digest it resolved to.

During 0.x a version reads no other version's state, so a deployment never goes back to an earlier version's
images.

Images of pull requests share the packages and are never deployed.

## Updating

The plugin's setup container (`setup.py`) keeps a deployment on the newest release of its line: the entry starts it by
itself once no task runs, and an Agent's `prepare` starts it when the owner asks. It moves only what it installed, on
`$TRADE_DATA/deploy/.env`: a deployment composed by hand (above) is refused (`NOT_MANAGED_HERE`) and nothing updates
it. To follow releases, install through the plugin into an empty data directory. The release host's release tick moves
that host ([remote/README.md](remote/README.md)).

A move pulls the release's images, keeps the release's own `compose.yaml` and image names at
`$TRADE_DATA/deploy/<revision>/`, names the images in the env file and runs `up -d`, which recreates exactly the
services whose image or definition changed. It checks that every service runs that definition, then points
`$TRADE_DATA/deploy/current` at it.

A setting edited in `$TRADE_DATA/deploy/.env` takes effect at the next move. To apply it before, once no task, replay or
Paper operation runs, run the command that `prepare` of the installed version then answers (`SETTINGS_CHANGED`). Never
edit `TRADE_DATA`, `TRADE_UID` or `TRADE_GID` there: no edit moves the data or gives it to another user.

Open Paper runs keep running through a version of the ledger's line (the owner, 2026-12-12, 「同线内升级不停运行」): their
runner and egress containers are not compose services and never reach the ledger or docker-api, so the move recreates
the services around them, as the release host's service moves do. It refuses (`BUSY`) while a replay or a
`paper compare` runs, while an open run's own runtime image, on which it stays (new runs start on the release's),
writes another runtime contract or checkpoint format than the release's Paper controller reads, or while a Paper
operation is in progress, with a runner running or not (a run starting, stopping, or about to be resumed or sealed; it
first takes and releases Paper's lifecycle lock, so one admitted before has finished). It fails if a run container was
restarted or replaced by `up -d`. A version of a later line ends the runs instead (a new data generation, below).

Last, it removes what nothing uses: replay stage containers exited over an hour ago, the services' own dangling
anonymous volumes, and this repository's images that no container runs and that neither the definition, the env file
nor a tag other than `pr-N` names; never another project's volume or an image without a name. Docker still refuses to
remove an image a container uses. A replay of an older trial pulls its pinned runtime digest again when it is gone. The
IDE's status bar says "Behind vX.Y.Z" while a newer version is released than the page's own (read from GitHub at most
hourly).

A version of a later line (a new minor version before 1.0, a new major one from 1.0) starts a new data generation,
even when its schema did not change, and the update does it before `up -d`
([design](../docs/plans/data-generation-in-release-20261123.zh.md),
[main](../docs/plans/main-is-the-ledger-in-use-20261123.zh.md)). The version's own code says which line it publishes
as, and, read-only against the running ledger (a stopped ledger is refused: start it first; a ledger directory without
its container too), where the ledger publishes, which branches it tracks and which line its `main` is, and whether it
reads the ledger's schema (`ledger service check`). A version of the same line that does not read it is refused (a
schema change needs a new line; the release workflow never releases one), and so are a version of an earlier line, a
ledger publishing anywhere but `TRADE_RESEARCH_ORIGIN` and a ledger without a line tag. An `.env` that does not name
it takes the repository the ledger publishes to and names it once the checks pass. Then the update publishes what the
old ledger holds to `main` (a failed publish stops it before anything changes) and reads `main` on DoltHub: it must
hold this ledger's line (archived as that line's branch at the new ledger's first start) or already the version's line
of the version's schema (fetched); an empty repository means the ledger is made here. Anything else on `main` stops
the update, for the owner to look at, and so does a repository that does not exist: create it once on dolthub.com,
public; no update creates one. Next it ends the old generation's Paper runs (the owner, 2026-12-01): it asks the
Paper controller to stop every run it has not sealed (the Paper page's Stop: working orders cancelled, then sealed
with its journal and runner log into the Paper database the archive keeps) and waits up to 30 minutes until the ledger
holds none unsealed and no runner runs. Then it stops the controller under Paper's lifecycle lock, so no run starts
after that look. A run that does not seal in time refuses the update by name (`PAPER_NOT_SEALED`): nothing is archived
and the earlier version's services go on. The user's confirmation in the IDE of this very version and line is what lets
it end them; a replay, a `paper compare` or a Paper operation under way still refuses the update (`BUSY`), and one that
begins while the runs are sealed does too, the runs already ended.
They cannot resume in the new generation, whose ledger holds none of their candidates. It then stops every service but the ledger and publishes once more (a ledger stopped
since an interrupted update starts again first, for that and to look for
Paper runs begun since, a ledger kept on this computer too; a failed publish stops the update here), stops the project, archives the ledger's data into
`$TRADE_DATA/archive/<UTC time>-<revision>/` (the contents of `dolt`, `dolt/paper`, `ledgers` and `dolt-backups` by
rename, the ledger's volume as `trade-dolt-data.tgz` before it removes the volume), and starts the ledger alone. Its first
start reads `main`: when it holds the earlier line, it pushes `main`'s head as the branch of that line's name (never
forced: a branch of that name holding other history stops it, `main` unchanged), fetches that branch back and checks
its head, and only then makes the new ledger, pushes its line tag and force-pushes it to `main` in place of the old
line's, checking that `main` now holds its head. The owner starting the release workflow for the version is the
authority for that rewrite. When another workstation already put the line's ledger on `main`, it fetches that instead.
The update puts `market.json` back into `ledgers`, removes every older archive it made, and goes on as above.
A deployment from before 0.10 is compose project `trade-ide`, whose names were other ones (`trade-ide-ledger-1`,
`trade-ide_trade-dolt-data`; today's are in [`names.py`](names.py)). Only this move takes it to `atelier`, and only a
plugin of 0.10 or later starts it (`PLUGIN_UPDATE`): an earlier one would not find the services after it. Once the new
ledger is healthy it removes the old project's containers, networks and volumes by their fixed names, the old
ledger's volume having gone when it was archived. A volume or network another container still uses, a
[Demo](../live/README.md) say, stays and is named in the setup container's log (`docker logs trade-setup`); the Demo reaches the new ledger once you run
`python3 -m deploy.live_demo up` again from a 0.10 checkout. What stayed goes with the next new line's move, once
nothing uses it, or by `docker network rm` and `docker volume rm` with the names given. A version that starts no new data generation there is refused, since it would start
an empty ledger beside the one in use.
A ledger kept on this computer (`TRADE_RESEARCH_ORIGIN=local`, First start) has no repository: the update publishes
and reads nothing, the new ledger is made here, and every older archive stays, since it is the only copy of that
line's ledger; only its market data (`market`, `market-retired`) goes. That holds for good: once a local ledger has
started a new line (`$TRADE_DATA/deploy/archives-kept`), a repository connected later publishes only the ledger then
in use, so later new lines keep every archive's ledgers too. The
market directory stays, unless its members were recorded under another universe rule than the version's (a rule is
raised only with a new line) or the version's line is the one whose import stores held months differently
(`market/directory.py` `REBUILT_LINE`, v0.7; a deployment that skips that line keeps its market): then its contents but the lock go into the same archive, as `market`, and market import
builds it anew from `TRADE_MARKET_ARGS`, which takes hours ([What the market range costs](#what-the-market-range-costs)). `$TRADE_DATA/deploy/generation.json` records the step and the line: an
interrupted cutover is finished by the next update of that line, from that step (before it began to archive, taking the
confirmation back in the IDE drops it; after, a version of another line is refused), and a first start that fails removes what it made and waits; the next update starts it again (one
under way it waits for; after 30 minutes it stops, the first start untouched, and says how to end a stuck one): pushing the archive branch again changes nothing. One
killed midway (out of memory, a power loss, a stop that took longer than Docker waits) leaves files without
`service.json`: `ledger service check` fails, the log says `BOOTSTRAP_REFUSED` and the update fails at once with that
reason (`FIRST_START_REFUSED`), until you reset it as [First start](#first-start) says and prepare again (the old ledger is in the archive and on
its line's branch; the new one is made again, or fetched when `main` already holds it). The env file names the new
images only once the old ledger is archived. Whatever stops the cutover before that leaves the earlier version the one
in use; whatever stops it after (the line's ledger not done with its first start) comes while
`$TRADE_DATA/deploy/current` still names the old definition. Either way prepare again, which finishes the cutover from
its step, instead of starting a service by hand. The
release host waits for this publication before its own cutover
([remote/README.md](remote/README.md#a-version-that-starts-a-new-data-generation)).

The new ledger starts empty while a line's holdout stays the same two years, so it takes over how often the earlier
ledgers looked at the market (table `earlier_look`, [the decision](../docs/plans/carry-holdout-looks-20261225.zh.md)).
Before Paper stops, the update has the old ledger count them (`ledger looks`, its own version's code) and refuses a
version without that command: update to the last version of its line first. It counts again after the last publish, writes
the result into `generation-looks.json`, beside `generation.json`, before the ledger is archived, and hands it to the first start in
`$TRADE_DATA/dolt-backups/earlier-looks.json`, which stays there, so that a reset ledger finds it again. A first start that would replace an earlier line's `main` without that file, as on
another computer, is refused, and so is any new ledger beside a file made for another line. Which
earlier lines, from v0.4 on, a ledger holds no looks of, the update, the ledger's log, `research status` and every
holdout reading say (`carried_looks`): right for a first installation, a lost count otherwise. v0.9's ledger does not hold the looks of v0.4 to v0.8: put them, once, in
`$TRADE_DATA/deploy/earlier-looks.json` (made as the decision says) before the update to the next line; it prints the
lines the new ledger counts, and removes the file. When `main` already held a ledger of the new line, that ledger's
count stands, and the update warns of what it lacks.

DoltHub shows a repository's default branch first: `main`, the ledger in use. Keep it so; the earlier lines' branches
are listed beside it.

Every other compose command on the workstation uses the same definition, project and env file, so no service is
created from a checkout, a worktree or a deleted directory (`--no-deps` keeps one service's recreate from recreating
ledger):

```bash
docker compose -p atelier --env-file "$TRADE_DATA/deploy/.env" -f "$TRADE_DATA/deploy/current/compose.yaml" up -d --no-deps paper
```

A version's images are admitted some minutes after its tag, once CI has checked it; until then nothing moves to it,
and the status bar keeps saying behind. A service's revision is the image label
`org.opencontainers.image.revision`:

```bash
docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' \
  "$(docker inspect -f '{{.Image}}' atelier-paper)"
```

docker-api runs the digest in `compose.yaml` (the default of `TRADE_DOCKER_API_IMAGE`, which only the release host's
release sets), and no pull moves it. A change to `docker-api/` takes two pull requests:
the change, then, after its `main` build, the digest of `ghcr.io/qoeop/trade-docker-api:sha-<commit>` in `compose.yaml`.
The next version moves it on a workstation (Updating) and on the release host
([remote/README.md](remote/README.md#compose-services)).
Reverting that line goes back to the previous proxy. A `main` build warns while the source is ahead of the pin.

Each restart takes seconds; what it interrupts decides when to make it:

- **ledger**: a command line write under way fails and is rerun as it is: writes are idempotent by
  operation. A replay holds no connection while its containers run, so only one that opens or seals its
  trial within the restart's seconds fails; `docker ps --filter network=none` lists running replay
  stages.
- **paper**: its runs are containers of their own and keep running; a comparison runs inside the
  daemon and is lost. `docker top atelier-paper` shows a running `paper compare`.
- **docker-api**: a comparison's replay attaches through it until it ends, for a pool over an hour; the same check.
- **market-import**: an import under way stops; the next round imports it again, since a file takes its place only
  once it is whole, and an abandoned temporary file is removed at the next import.
- **ide**: the page reconnects by itself.
