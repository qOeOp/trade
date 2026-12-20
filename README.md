# Trade research

Verifiable research infrastructure for agent-driven trading — pinned
[NautilusTrader](https://nautilustrader.io/) replays and a public Dolt research
ledger.

Agents develop complete single-file Nautilus strategies in temporary directories
and publish source bytes, revisions and derivation relations to Dolt. This
repository maintains the Agent rules and skills, shared replay, evidence checks
and runtime image build inputs. A replay runs the Binance USDⓈ-M perpetuals its runner arguments
name (`--symbols`, or every monthly universe member with `--universe pool`) in one fixed-capital
native margin account.
The published NautilusTrader package owns data,
orders, fills, risk, execution, portfolio accounting and reports.

## Start here

This product is self-hosted for one operator: you run your own ledger, market directory and server. It has no accounts
and no hosted multi-user mode. An Agent (Claude Code, Codex or Antigravity) does the research; you choose the research lines.

Know these before you start:

- **Your research can be public and permanent.** A ledger you give a DoltHub repository publishes complete strategy
  source, results and judgments: a deployment soon after every change ([how soon](#the-ledger-and-the-market)).
  DoltHub history cannot be taken back. A deployment can instead keep its ledger on your computer only, published
  nowhere until you connect DoltHub, and then with its whole history.
  Market data comes from Binance's public archives under non-commercial terms, and a public ledger carries readings
  derived from it: [Licence and data attribution](#licence-and-data-attribution).
- **Binance must answer from your host.** It refuses some regions and hosting providers: see
  [What the market range costs](deploy/README.md#what-the-market-range-costs), which also gives the disk and memory measured.
- **Paper trading needs no credential**: Binance public data and simulated fills. **Live trading (`live/`) is an
  engineering trial outside what this release supports**: it has run only on the operator's own account. A run can
  trade [Binance Demo Trading](live/README.md#demo) instead, with its own keys and no real funds; a `live` run means a
  real account. Do not connect one. Live trading places real orders with real money, a loss can exceed the
  limits you set, and nothing in this repository is investment advice.

You need a `git clone` (a ZIP has no revision for runs to record), Docker with a linux/arm64 or linux/amd64 engine (every
replay runs in an image), Python 3.14 and [uv](https://docs.astral.sh/uv/).

**With the deployment** (ledger service, market upkeep, IDE, paper trading): its page asks on first start for a
DoltHub account and a public repository, or keeps the ledger on this computer only. Follow [`deploy/README.md`](deploy/README.md), or for a server
[`deploy/remote/README.md`](deploy/remote/README.md).

**Command line only**: with [Dolt 2.7.2](https://github.com/dolthub/dolt/releases/tag/v2.7.2), and nothing published until
you run `ledger publish`:

```bash
uv sync --frozen
export RESEARCH_DOLT_BINARY=/path/to/dolt
uv run --frozen python -m cli.main ledger init --name research --kind active \
  --service-root "$HOME/.local/share/trade/dolt" \
  --backup-root "$HOME/.local/share/trade/dolt-backups/research"
uv run --frozen python -m cli.main market init --name market --kind active \
  --root "$HOME/.local/share/trade/market"
uv run --frozen python -m cli.main market follow --bars-from 2020-01
```

A checkout's research writes to this active ledger are refused (`LEDGER_WRITE_OUTSIDE_IMAGE`): research runs
through the deployment's Atelier tools, and a checkout writes a ledger from `ledger temp`.

`market follow` keeps running, so give it its own terminal; its first round starts after 5 minutes. It imports every
eligible contract (about 26 GB, 10 to 15 hours the first time); `--bar-symbols` narrows it for a quick look, and
narrows the monthly universe and the report's basket to that list ([`deploy/README.md`](deploy/README.md#what-the-market-range-costs)).

Then [start research](docs/operator/README.md#start-research) with your Agent.

Running it from day to day (Paper, Live, backups, updates): the [operator manual](docs/operator/README.md), its
[FAQ](docs/operator/faq.md) and [troubleshooting](docs/operator/troubleshooting.md).

## Run a research line

With what [Start here](#start-here) lists installed, Agents use one entry, the command line
[`cli/`](cli/): `<noun> <verb>` commands that each
print one JSON result, or a coded refusal with its repair commands on standard error and exit 1.
Every replay runs in the CI-built replay image; the
[`research-round` skill](.agents/skills/research-round/SKILL.md) holds the order of the commands
for a registered, sealed run. The current `replay-contract@v8` contract runs one complete source file
whose native `Strategy` entry class supplies `replay_diagnostics` and `replay_integrity_findings`
and holds every rule, sizing included; the runner takes no strategy parameter.

`runtime_contract` names the replay interface and execution conventions as `replay-contract@v8`;
its version is separate from the image digest, which pins the implementation. The host image layout
and in-image probe declare the same contract; the ledger stores none, since a contract change starts
a new ledger.

```bash
uv sync --frozen
uv run --frozen python -m cli.main --help
uv run --frozen python -m cli.main research status
uv run --frozen python -m cli.main replay run --help
```

`--ledger` names a ledger profile (a file path, or a name in the profile directory
`~/.local/share/trade/ledgers`, overridden by `TRADE_LEDGER_HOME`; default the active ledger) and
`--market` the market profile (default: the active market profile in that directory, which
the report readers also use). Runner arguments (window and instrument scope) follow `--`. Each profile
says what it `holds` (research, paper or market) and its lifecycle `kind` (active, isolated, temporary;
null for a reader's).

### The ledger and the market

The research ledger is `ledger/schema.sql`, its generation `ledger.db.SCHEMA_VERSION`. Each execution
has one `trial_id`; its sealed run uses that same primary key. Commands and registration bodies use
`--trial-id` and `control_trial_id`. A trial records the market day it read as `market_day`: a day of the
market directory (`market/README.md`), independent of the ledger's versions. Paper's runs are not research:
they live in a separate `paper` database (`ledger/paper.sql`) that is never published.

Creating or switching the active ledger or market needs the user's authority ([`AGENTS.md`](AGENTS.md) owns
that list). A new ledger does not erase previous research exposure or transfer
an old line's qualification; continuing across ledgers needs an explicit handoff before research resumes.
The command below is for a fresh installation:

```bash
uv run --frozen python -m cli.main ledger init --name research --kind active \
  --service-root "$HOME/.local/share/trade/dolt" \
  --backup-root "$HOME/.local/share/trade/dolt-backups/research"
```

Clean prechecks keep their original identity, stage outcomes, logs, summary, audit, review and
semantic fingerprint in Dolt. Their native tables are cache. Read an original cache with
`replay report --trial-id N --directory /tmp/original`; after a cache loss use
`replay reproduce --trial-id N --output /tmp/rebuilt`, then `replay report --trial-id N
--reproduction /tmp/rebuilt --reproduction-trial M`. `M` is the new explore execution, not a new
economic result or review. A successful exact reproduction of a trial the exposure check does not
count (the registration's cited short precheck, a precheck that sealed no result, or a trial of
its retry chain) rereads bytes already accounted for and is not counted either. Failed or changed
reproductions remain recorded exposures. Failed/incomplete prechecks and prechecks without a usable fingerprint retain
their original reports; a later success never replaces their original facts.

A research or history run's native reports are cache too. `replay run --output /tmp/run-N`
keeps its working directory (a new path under the temporary root); without `--output` it is
removed once stored. Read the kept directory with `replay report --trial-id N --directory
/tmp/run-N` (or `tables()` with that directory): every report file must match the run's sealed
capture. Without one, use `replay reproduce` and `--reproduction` as above.

`ledger init` refuses a profile or database that exists, and an active ledger whose service or
backup lies in the checkout or a temporary directory. A failed `ledger init` removes the database,
accounts and branch grant it created; grants and accounts left by a dropped database of the same
name are replaced. Rebuilding the active ledger needs the user's authority:

1. Stop every session that uses it. With the code of the old schema generation (a new generation's
   code refuses the old ledger with SCHEMA_MISMATCH), sync its backup with `ledger export`; then move
   its profile file (`research.json` in the profile directory) and its backup directory (the whole
   history, readable by Dolt) into an archive outside the checkout.
2. Drop the database as the service administrator (`root`, password in the service's `service.json`).
3. Run the `ledger init` above with the same name and `RESEARCH_DOLT_BINARY` pointing at Dolt 2.7.2,
   then `ledger export` and `ledger review`.

Tests, demos and engineering trials use
`ledger temp` (a throwaway service and database under the temporary root, its profile file printed
for `--ledger`) and stop it with `ledger service stop` before deleting the directory. The Dolt
integration tests start their own throwaway services (`tests/ledger/dolt.py`) with the Dolt 2.7.2
binary in `RESEARCH_DOLT_BINARY` or on PATH, and skip without it.

Market data (Binance public USD-M perpetual data, imported month by month, and the monthly
pool) lives in a market directory of plain Parquet files ([`market`](market/README.md)); a replay
cites one market day, the last day it includes. `market coverage` reports which months a market day holds (the first
imported month has no pool members: membership counts the trading days before a month). An empty one is made with (the active one needs
the user's authority; the deployment's is `$TRADE_DATA/market`, `deploy/README.md`):

```bash
uv run --frozen python -m cli.main market init --name market --kind active \
  --root "$HOME/.local/share/trade/market"
```

Research needs no exchange trading credential. Persistent research data lives only in the Dolt research
ledger, its `dolt_backup` copy and its public DoltHub copy, when it has one; `/tmp` reports are working copies. A stored
run binds the strategy revision, actual image manifest digest, platform, inputs
and resolved configuration.

Both are public, the ledger once it has a DoltHub copy. The research ledger is on DoltHub: after `dolt login`, name its repository once (the
administrator copies the login key into the service's own Dolt home). Commands that change it only commit
locally: the compose ledger service publishes what the copy lacks every 5 minutes, retrying a failed publish the
same way, and `ledger publish` publishes at once, the only publisher without the deployment (the page's status bar
names a copy still behind after 15 minutes). A first `--remote` that fails is not kept, so a mistyped repository can be corrected; once it has taken
the ledger it stays:

```bash
uv run --frozen python -m cli.main ledger publish --remote https://doltremoteapi.dolthub.com/<owner>/<repository>
```

The market directory has no copy: if lost, it is recomputed from the Binance archives (`deploy/README.md`).

The documentation is published at [Trade 研究文档](https://qoeop.github.io/trade/zh/).
Build the original Next.js/Fumadocs site locally with
`npm ci --prefix docs-site && npm run build --prefix docs-site`; the static
export is `docs-site/out`.

## Licence and data attribution

The code is under the MIT License ([`LICENSE`](LICENSE)); the components the images and the page carry keep their own
licences ([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). The MIT License covers neither market data nor what is
computed from it.

Market data: [Binance Vision](https://data.binance.vision) historical archives, © Binance, under the [Binance
Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md) v1.0 and
the [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License](https://creativecommons.org/licenses/by-nc-sa/4.0/)
(CC BY-NC-SA 4.0), provided as is, without warranties. This product does not redistribute the archives: a market
directory is downloaded by each deployment. It changes them only by converting them to Parquet and computing replays
over them. The readings a ledger stores from those replays (metrics, report measures, cycles, daily returns, audit
and eligibility verdicts) are derived from Binance Vision data: wherever a ledger is published, its DoltHub copy
included, those readings are licensed under CC BY-NC-SA 4.0 with this attribution, as the terms' §4.5 requires. The
terms also limit use to non-commercial purposes (§3.4, §4.1–4.4); checking that your use fits them is yours. This
project is not affiliated with, sponsored or endorsed by Binance.

## Repository map

- [`AGENTS.md`](AGENTS.md): always-loaded Agent rules: authority boundaries, when to write product code, and where things go.
- [`.agents/skills/`](.agents/skills/): on-demand skills: `research-start`, `research-round`, `nautilus-report-analysis`, `research-sources`, `video-evidence` and `product-doctor`; `.claude/skills` links here.
- [`.agents/evals/`](.agents/evals/): one eval suite per skill (`.agents/evals/<skill>/<case>/`), run from the repository root with `claude plugin eval .agents` (`--case <glob>` picks cases). `.agents/` is the plugin root ([`.agents/.claude-plugin/plugin.json`](.agents/.claude-plugin/plugin.json)): the runner scans the plugin root for the suites and refuses links or roots over 20000 entries, so the suites sit beside the skills instead of at the top level; results go to the ignored `.agents/evals/results/`.
- [`engine/`](engine/): the native replay (`config`, `load`, `run`, `report`), the independent auditor (`audit.py`), the semantic fingerprint (`compare.py`), engineering parity (`compare_reports.py`), paper trading (`paper.py`: one strategy on live Binance public data with Nautilus Sandbox fills, no credential) and the operator-only Live runner (`live.py`, [Live execution](live/README.md#live-execution)).
- [`engine/runtime/`](engine/runtime/): build inputs of the replay image (Python, Nautilus and the replay closure) and of the execution image Paper and Live run, built by CI ([`runtime-image`](.github/workflows/runtime-image.yml)); strategy bodies are excluded.
- [`cli/`](cli/): the command line, the one entry Agents use: the noun-verb dispatch and the strategy scaffold templates of `candidate new` and `candidate export` (`cli/templates/`).
- [`ledger/`](ledger/), [`registration/`](registration/), [`replay/`](replay/), [`report/`](report/): the research ledger and Paper's database (`schema.sql`, `paper.sql`) with the Dolt service compose runs, its first-run page and the read-only mirror (`ledger/service.py`, `first_run.py`, `replica.py`), the `ledger sql` read guard (`ledger/sql.py`: a statement whose first word is a read keyword and that names no GET_LOCK, else `WRITE_VIA_SQL`; the reader account on a pinned revision refuses the rest), registration and admission, the one replay entry, economic-evidence qualification and the report readers.
- [`shared/`](shared/): the profile directory (`profiles.py`), the coded refusals (`refusals.py`) and the temporary and checkout paths (`paths.py`) the packages share.
- [`runtime/`](runtime/): runtime image identity (digest pinning, the in-image probe, main builds) and the isolated container command.
- [`crosscheck/`](crosscheck/): the comparison Paper and Live share (`paper compare`, `live compare`): a run's declaration replayed on the archive as no trial and compared with what ran.
- [`paper/`](paper/): the paper-run controller and the daemon behind the IDE's Paper panel.
- [`live/`](live/): the Live control behind the IDE's Live page, and `live status|logs|stop`.
- [`market/`](market/): the Binance market directory (plain Parquet files), its monthly universe, lifecycle manifests, coverage facts and the per-day Catalog export.
- [`deploy/`](deploy/): the base deployment, one compose project (ledger, market-import, paper, docker-api and the IDE) and the Dockerfile of its three images; [`deploy/remote/`](deploy/remote/README.md) adds what a server needs, automatic release of version tags included ([How a version reaches the host](deploy/remote/README.md#how-a-version-reaches-the-host)).
- [`ide/`](ide/): the trade IDE, a page onto the research; its first view is the research graph, with its stdlib tool: the research graph format, the view-model layout and the web renderer; beside it the Market page's data (`ide/overview/`). Research happens in your own Agent, through the MCP server, not in the IDE.
- [`mcp_service/`](mcp_service/): the MCP server, one tool per research product command, those that run Docker as tasks (`python -m mcp_service`).
- [`docs/rd/`](docs/rd/) (published at https://qoeop.github.io/trade/): the research-chain site: rules, architecture and decisions. Functions and skills are read from the code and `.agents/skills/`. Chapters are written in Chinese only (`.zh.mdx`).
- [`docs/operator/`](docs/operator/README.md): the operator manual, FAQ and troubleshooting, for the person who runs the product.
- [`docs/plans/`](docs/plans/): storage decisions, field reviews and notes from past work; each says when it was written, and the code wins where they differ.

The vendored Nautilus source and the former backtest, market-data and
strategy-authoring services were removed (#1458); `services/video-note-mcp/`,
restored as an independent tool (#1468), was retired in favour of the
`video-evidence` skill (#1507). CI is in `.github/workflows/`. A PR changing only `docs/` or
`.agents/evals/` skips the tests in `quality`; every commit on `main` runs them. Image builds use
`pyproject.toml` and `uv.lock`; a change that should preserve strategy, dependency or data
behavior needs a fresh paired native replay before claiming parity.
