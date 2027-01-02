# Operator manual

For the person who runs this product: you install it and choose the research lines; an Agent
does the research. Read [Before you start](../../README.md#before-you-start) first: what you publish is public and permanent, and
Binance must answer from your host. Also: [FAQ](faq.md) and [Troubleshooting](troubleshooting.md).

## Install

1. Check that Binance answers from your computer:
   `curl -sS -o /dev/null -w '%{http_code}\n' https://fapi.binance.com/fapi/v1/time` must print `200`.
2. Install the plugin ([Install](../../README.md#install)) and ask your Agent to set up Atelier. It shows what setup would do and
   waits for your yes, and asks for the data directory (`TRADE_DATA` below).
3. Tell it which market range to import. Every eligible contract since 2020-01 takes 10 to 15 hours; a few contracts are
   enough for a first replay. [What the market range costs](../../deploy/README.md#what-the-market-range-costs) gives disk,
   memory and time, and what a short list distorts.

Without the plugin, follow [`deploy/README.md`](../../deploy/README.md) from a checkout (nothing updates that deployment), or
[`deploy/remote/README.md`](../../deploy/remote/README.md) on a server.

## First run

Open <http://127.0.0.1:8765/>. The page asks for your DoltHub repository and shows the public half of a key the
ledger service made; add that key to your DoltHub account and press **Set up public ledger**. An empty repository
starts a new ledger; one holding a ledger continues it. **Keep it on this computer** needs neither. Setup then finishes by itself
([First start](../../deploy/README.md#first-start)).

Then wait for the market: the status bar says **Market: caught up** when the import has the range you chose.
`docker compose -p atelier ps` shows `market-import` unhealthy while it is still importing or stopped.

## Start research

Say "start research" to your Agent. It checks the services and
the ledger, offers the research lines that can start now and waits for your choice. It stops and asks before
anything [`AGENTS.md`](../../AGENTS.md) reserves for you; everything else it decides.

The IDE shows what it does: versions, runs and their reports. To check the ledger yourself, from the checkout:

```bash
export TRADE_LEDGER_HOME="$TRADE_DATA/ledgers"   # the deployment's profiles; skip it if TRADE_DATA is the default
uv run --frozen python -m cli.main research status
```

## Paper

Paper trading runs a version on Binance's public live data with simulated fills; it needs no credential. It
reads the current month's contract membership and bars from your market, so keep the market import current.

- **Start**: hover a version and press **Run paper…** (or pick it in the version's menu), name the contracts and press
  **Start**. The account is the replay's: 100,000 USDT margin.
- **Watch**: the Runs page (**Toggle Runs page**, ⌥8). The status bar names running runs with missing bars or
  protection gaps.
- **Stop**: **Stop and seal**. Working orders are cancelled, open positions stay at their last price, and a sealed
  run cannot be resumed.

Each run reserves memory; when a start is refused for memory (`PAPER_MEMORY_FULL`), stop a running run first. Details: [Paper
trading](../../paper/README.md#paper-trading).

## Live

Live places real orders with real money, and you alone operate it: you save the exchange credential and start every
run. An Agent changes Live code but never starts a run, places or cancels an order, or reads a credential.
[Before you start](../../README.md#before-you-start) says why this release does not support it: read that before connecting an
account.

Live runs only on a server, whose every release pairs the Live control ([Live control
pairing](../../deploy/remote/README.md#live-control-pairing)). Then, in the IDE:

1. **Live settings…**: enter the API key and secret, **Save credentials**. A key that can withdraw is refused.
2. **New live run…**: on the launch page choose the strategy, the account and the limits, optionally **Check account**,
   then **Start live run**, which arms the start, and **Confirm start**, which starts it.
3. **Request stop** to stop. Closing the page does not stop a run, and a stop request alone does not prove the
   account is flat: check the account.

Back up the Live root after each run ([Backing up the Live root](../../deploy/remote/README.md#backing-up-the-live-root)).

## Backups

| What | Where it lives | Copy |
|---|---|---|
| Ledger | the `atelier-dolt-data` volume | DoltHub, on the ledger service's publish round ([how soon](../../ledger/README.md#publishing)), when it has a repository; with or without one, a local backup in `$TRADE_DATA/dolt-backups/research`, synced every 5 minutes while the service runs. A ledger kept on this computer can have a second location, an external disk say, set on the IDE's page |
| Market directory | `$TRADE_DATA/market` | none: market-import recomputes it from Binance's archives |
| Paper runs | the `paper` database in the same volume; run directories in `$TRADE_DATA/dolt/paper` | a local backup of the database in `$TRADE_DATA/dolt-backups/paper`, synced every 5 minutes while the service runs; never published |
| Live root (server) | `/var/lib/trade-release/live-root`, outside `TRADE_DATA` | yours to make |

To refresh the local backup at once and check the ledger against it, run these. Both read the backup with Dolt, which the
ledger container has and the host need not:

```bash
docker compose -p atelier exec -T ledger python -m cli.main ledger export
docker compose -p atelier exec -T ledger python -m cli.main ledger review   # HISTORY_UNCHECKED: no backup yet
```

There is no restore command. A new host with empty directories, given the same DoltHub repository on its first
start, clones the ledger from it; writes not yet published are lost. For a ledger kept on this
computer only, [the steps back](../../ledger/README.md#back-from-the-local-backup) restore the local backup by hand; that
replaces the ledger, so it is your decision. Keep `$TRADE_DATA/deploy/.env` (it names the images and
directories) and the DoltHub key directory `$TRADE_DATA/dolthub`.

## Update and roll back

[Updating](../../deploy/README.md#updating) moves the images to the last admitted version and restarts only the
services it changes. During 0.x a deployment never goes back to an earlier version's images
([Image versions](../../deploy/README.md#image-versions)). The author's server follows version tags by itself, and a
merge to `main` is not a release ([How a version reaches the host](../../deploy/remote/README.md#how-a-version-reaches-the-host)):
[Rolling back](../../deploy/remote/README.md#rolling-back).
