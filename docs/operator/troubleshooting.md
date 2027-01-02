# Troubleshooting

Every command prints one JSON result, or a refusal on standard error with exit 1: `code`, `message`, `missing`,
`write_status` (whether anything was written) and `next_actions`, the repair. Read `next_actions` first; this page
adds what a refusal cannot say. The services' own account is `docker compose -p atelier logs <service>`.
Back to the [operator manual](README.md).

## Where to look

| Question | Command or place |
|---|---|
| Are the services up? | `docker compose -p atelier ps` |
| What did the ledger do on start? | `docker compose -p atelier logs ledger` |
| Is the market import current? | the status bar's **Market:** entry; `docker compose -p atelier logs market-import` |
| Is the public copy behind? | the status bar's **Public copy** entry; Settings, **About this deployment** |
| Is the ledger whole? | `docker compose -p atelier exec -T ledger python -m cli.main ledger review` |
| Which build runs? | **About this deployment**, or the image label in [Updating](../../deploy/README.md#updating) |

Host commands read the deployment's profiles in `$TRADE_DATA/ledgers`: set `TRADE_LEDGER_HOME` to it unless
`TRADE_DATA` is the default `~/.local/share/trade`. A `LEDGER_UNKNOWN` refusal usually means it is not set.
A `DOLT_BINARY` refusal on the host means the command reads a Dolt backup: run it in the ledger container
(`docker compose -p atelier exec -T ledger python -m cli.main ...`), which has Dolt.

## First start

| Code | What to do |
|---|---|
| `BOOTSTRAP_REFUSED` | The ledger found files but no `service.json`, or an `earlier-looks.json` made for another line (the log names it). Check that `TRADE_DATA` names the right directory before removing anything; [First start](../../deploy/README.md#first-start) says what to do in each case. |
| `BOOTSTRAP_FAILED` | The repository could not be cloned or holds no ledger. A repository that does not exist shows as "permission denied". Fix the name on the page and press again. When it says that nothing here says how often the earlier line's ledger looked at the market, the name is right: that ledger moves to a new line by an update on the computer that runs it. Update there first, then start here again. If that computer is gone, take down what started here (`docker compose -p atelier down`), install the last version of the earlier line, let it fetch the ledger, and update from it. |
| `DOLTHUB_CREDENTIALS` | `$TRADE_DATA/dolthub` holds something other than a key, or `TRADE_UID` cannot write it. Empty it, or make it as `TRADE_UID`. |
| `up -d` never finishes | The ledger waits for the page for up to 6 hours. Finish on the page; if `up` gave up meanwhile, run it again to start paper. |

## Ledger and publishing

| Code | What to do |
|---|---|
| `LEDGER_UNAVAILABLE` | The service is down or busy. A command already retries a running service that does not answer or accept for about 90 s, and the message then says how often it tried; otherwise retry after a minute. Then `docker compose -p atelier restart ledger` (a write under way is rolled back and rerun as it was). |
| `DOLT_SQL_ERROR` with "no space left on device" | Free disk space, then `docker compose -p atelier restart ledger`, in that order: after one failed write Dolt refuses every later one until it restarts, while reads and health go on. |
| `PUBLISH_FAILED` | The change is stored locally; only the DoltHub copy is behind. Check the network and the key; the service retries on its publish round ([how often](../../ledger/README.md#publishing)), or run `ledger publish`. A key added while the service ran needs `restart ledger`. |
| `PUBLISH_REJECTED` | The DoltHub copy changed elsewhere. Nothing is forced; find out who wrote it before anything else. |
| `REMOTE_MISMATCH` | The ledger already publishes to another repository. Changing it is a decision, not a repair. |
| `SCHEMA_MISMATCH` | The code and the ledger are different schema generations. Use the checkout and images of the ledger's generation ([Another generation](../../ledger/README.md#another-generation)). |
| `LEDGER_CORRUPT` | Stop writing and keep everything as it is. A published ledger is started again from DoltHub; no product command restores a local backup. Keep the local backup too: it may hold records DoltHub lacks. For a ledger kept on this computer only, [the steps back](../../ledger/README.md#back-from-the-local-backup) need your decision. |
| `BACKUP_DIVERGED` on `research` | The local backup holds a commit the ledger's history lacks; nothing was synced. Stop writing and keep both as they are. `ledger review` checks the ledger against the backup, which may hold records DoltHub lacks. |
| `BACKUP_DIVERGED` on `paper` | Keep the backup: Paper runs have no other copy. After a reset it means that the old Paper backup was not moved aside ([First start](../../deploy/README.md#first-start)). |

## Market

| Code | What to do |
|---|---|
| `SOURCE_UNREACHABLE` | Binance or its archives did not answer. HTTP 451 or 403 means Binance refuses your region or hosting provider: no retry helps; the host must change. Otherwise the next round retries; nothing was committed. |
| `MARKET_EMPTY`, `UNIVERSE_NOT_COVERING_WINDOW` | The market does not hold that period yet. Wait for the import, or widen `TRADE_MARKET_ARGS` and restart market-import. |
| `MONTH_EXISTS` | That month is already stored; months are never rewritten. A lost `funding/` file needs the recompute in [The host's command line](../../deploy/README.md#the-hosts-command-line). |
| `CONCURRENT_IMPORT` | Another import holds the lock. Wait. |

## Replays and images

| Code | What to do |
|---|---|
| `LEDGER_WRITE_OUTSIDE_IMAGE` | The active research ledger takes writes only from the service image: research through the Atelier research tools. A checkout is for developing the product, with a ledger from `ledger temp`. |
| `RUNTIME_UNAVAILABLE` | Docker could not pull or inspect the runtime image. Check `docker pull` of that image by hand; a hung credential helper (`credsStore` in `~/.docker/config.json`) is a common cause. |
| `SOURCE_UNKNOWN` | A sealed run records the commit it ran from, and the product is neither a Git checkout nor a product image: run it from a `git clone` or from its image, not from a downloaded archive. |
| `RUNTIME_MISMATCH` | The local image disagrees with its recorded identity. Pull it by digest again; if it still disagrees, report the image. |
| `RUNTIME_NOT_MAIN` | A reproduction on another image needs a `main` build of the runtime: merge first, then rerun on the `main` runtime. |

## Paper

| Code | What to do |
|---|---|
| `PAPER_MEMORY_FULL` | No room for another run. The message says which limit it met (the host's memory, or `TRADE_PAPER_MEMORY`) and what frees it. |
| `PAPER_RECOVERY_UNDECLARED` | The source does not declare Paper recovery, so an interruption would end its run. `candidate publish` refuses such a source; `paper start` refuses a candidate published before that check. Ask the Agent for a new version with `PAPER_RECOVERY = 1`, `on_save` and `on_load`, with its own research replays, and start that. |
| `PAPER_RECOVERY_UNSUPPORTED` | The source declares that it can be resumed, but it sets a timer or does not subscribe as a resume needs, so no interruption of its run could ever be resumed. Ask the Agent for a new version that changes what the message names, with its own research replays, and start that. |
| `PAPER_RECOVERY_DIVERGES` | Replayed with a simulated restart, the source traded differently than without one, so a restart in Paper would change its decisions. Ask the Agent for a new version whose `on_save` and `on_load` keep all its state, and start that. If they already do, the cause may be that its contracts act on state they share on the bar that writes it, which happens in a random order in each run: the new version acts on it from the next bar. |
| `PAPER_RECOVERY_UNCHECKED` | The restart check's replay ended without a verdict; its problems say why (the source refused, the market or the runtime). Fix that, then start again. |
| `PAPER_START_FAILED` | The containers did not start; the run is sealed with the error in its `runner.log`. If the message says it could not be sealed (Docker stopped answering), the run stays declared: once Docker answers, `paper seal` it. Fix Docker, then start a new run. |
| `EMPTY_SYMBOLS` | An empty contract list or a repeated contract. |
| `UNIVERSE_EMPTY` | No contracts given and the market has no members for the current month yet. |
| "Paper not answering" in the toolbar | `docker compose -p atelier restart paper`; runs keep going in their own containers meanwhile. |

## Live

Live refusals start with `LIVE_` and say what they need in their message. Two to know: `LIVE_KEY_WITHDRAWAL` (make a
key without withdrawal permission) and `LIVE_ACCOUNT_OWNED` (another run holds the account; wait for it to end).
A run whose outcome is unclear is handled as [Unresolved Live runs](../../live/README.md#unresolved-live-runs) says:
check the exchange account itself.
