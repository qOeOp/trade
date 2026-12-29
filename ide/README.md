# ide

The trade IDE: a local page onto the research, Paper and Live. Its first view draws one research line as a graph. Building the
page needs node and npm:

```bash
uv run --frozen python ide/ide.py serve --ledger=PROFILE [--port=8765] [--dev-assets=URL] ...   # --help lists every option
node ide/overview/src/main.ts [--host=127.0.0.1] [--port=8768]
```

Design rationale and detail: [`docs/plans/ide-readme-rationale-20261214.zh.md`](../docs/plans/ide-readme-rationale-20261214.zh.md).

## Service

`ide.py serve` serves one ledger's graph as a page that follows the ledger. It reads the product through its command line and
imports no product package but `shared`; `research_graph/serve.py` has the routes, what is cached and for how long, and the
checks of each request.

- **The view.** The page reads `/api/view?line=&since=&at=` (200 a view, 202 a state, 503 the failure while no head can be read)
  and follows `/api/events` (Server-Sent Events, a heartbeat every 15 s). Without `line` the graph is the only open line's; with
  several open the page lists them. An explicit `at` always reads exactly that snapshot.
- **Following the head.** While a page without `at` is open the head is read every 5 s; with `--research` (a mirror) it comes
  from the mirror's controller, which syncs from DoltHub every 60 s. When it moves, the page replaces its view in place and keeps
  the selected version. A failed refresh is told over the view the page holds, and the status bar names the update's target
  apart from the snapshot shown. A hidden page closes its stream and stops its polls. A phone draws no graph and reads neither.
- **The Research line menu** lists every line, closed ones too (`/api/lines`), and the open line's gates before the next
  registration (`/api/state`). Switching changes `?line=`; it writes no selection to the ledger. A failure of `/api/lines` does
  not block a valid graph.
- **Access.** Only the configured Host is served, cross-site requests are refused and no CORS header is sent. A POST must come
  from the page itself (`Sec-Fetch-Site: same-origin`) and carry the token the service generated at start and put in the page
  (`X-Trade-Paper-Token`).

| Option | What the page gets |
|---|---|
| `--paper=URL` | `/api/paper/` from the paper daemon (`python -m cli.main paper serve`, port 8767; `paper/serve.py`): ▶ and ■ on each version and the Runs page. ▶ asks where to run once a remote machine is registered (Settings → Remote machines); a run there is known as `<machine>/<id>`. The daemon writes only through the command line ([design](../docs/plans/paper-trading-design.zh.md)) |
| `--overview=URL` | GETs under `/api/overview/` (any other method is 405) from the market overview service (`overview/`, Node 24, no runtime dependencies): the Market page. It reads public market data and headlines with no credential and keeps everything in memory ([design](../docs/plans/ide-market-overview.zh.md)); check it with `npm test` and `npm run check` there |
| `--market-import=FILE` | `/api/market-import`, the status file `market follow` writes, with `stale` once its round began over 26 hours ago (503 without a readable status); the status bar names the service's state |
| `--execution-plane` | the release host's Web: Paper, Live, `/api/lines`, `/api/readings`, `/api/about` and `/api/market-import` only. The graph, every read behind it and `/api/market/local` answer 409 `RESEARCH_ON_WORKSTATION`. It opens on Runs, and the toolbar's Version picks the version for Run paper and Live's launch |

## Developing the page

`--dev-assets=URL` serves the page from a Vite dev server of `web/` instead of the built page, with hot updates. The browser
opens only the IDE's address, so Paper, setup and Live actions pass the same Host, same-origin and token checks as in
production. Both must be on loopback: serve refuses `--dev-assets` off loopback or with a `--host` that is not. `npm run dev`
listens on `127.0.0.1:5173` only; another server on that port stops it.

Against an isolated temporary ledger (nothing touches the active one), each in its own terminal:

```bash
cd ide/web && npm ci && npm run dev
uv run --frozen python -m cli.main ledger temp            # prints "profile": a profile file path, and "root"
uv run --frozen python ide/ide.py serve --ledger=PROFILE --port=8775 --dev-assets=http://127.0.0.1:5173
```

For Paper too, give the temporary root a Paper database and a daemon, and add `--paper=http://127.0.0.1:8777` to serve:

```bash
TRADE_LEDGER_HOME=ROOT uv run --frozen python -m cli.main ledger init --name=dev-paper --kind=temporary --holds=paper --service-root=ROOT/p
uv run --frozen python -m cli.main paper serve --ledger=ROOT/dev-paper.json --research-ledger=PROFILE --port=8777
```

Against this machine's own ledger (the compose `ledger` service on `127.0.0.1:13330`, read with the profile the
command line already uses; the page only reads it, and the compose IDE keeps 8765):

```bash
cd ide/web && npm ci && npm run dev
uv run --frozen python ide/ide.py serve --ledger=PROFILE --port=8775 --dev-assets=http://127.0.0.1:5173
```

Then open `http://127.0.0.1:8775/`. Python changes under `research_graph/` need serve restarted; page changes do not.
`ledger service stop --ledger=PROFILE` and removing the root end a temporary ledger.

## Deployment

The IDE runs in the product's compose deployment: [`deploy/`](../deploy/README.md).

## Stages

| Stage | Input → output | Owns | Module |
|---|---|---|---|
| Extract | ledger → `graph.json` | what the ledger holds about one line | the product command `research graph` |
| Contract | `graph.json` → problems | the shape of a graph | `schema/graph.schema.json`, checked by the tests (`tests/research_graph/graph_contract.py`) |
| Layout | `graph.json` → `view.json` | what to draw and where, in research units | `research_graph/layout.py` |
| Render | `view.json` → page | pixels, colours, labels, interaction | `research_graph/render.py`, `web/` |

Stages hand over only through these documents, so each can be replaced alone.

## Graph (`research-graph@4`)

One research line from one source: the line, candidate versions with parent,
change, complete strategy source, duties, hypothesis, predictions and outcomes, registration, control, trials with
readings and eligibility, comparison, source reviews, interpretation and status; timed events
(judgments, a priority judgment recording a change of approach or a line decision as its own kind, line changes,
eligibility changes); and `gaps`. It holds no conversation or host state.
Unknown values are null. The schema is authoritative.

## View model (`research-graph-view`)

Served by `/api/view`: a manifest (`line`) and `widgets`, one per `type`. Each widget is
self-contained, so each can be drawn, cached or sent on its own; where it goes and its title are the page's.
Positions are in research units, never pixels.

| Type | Content |
|---|---|
| `summary` | the current recommendation, its reading, how many research runs and recommendation judgments it has held through, version and run counts, masked runs |
| `lineage` | `axis` (positions: the line's n-th trial at n, other lines' trials taking no room; `max`, `scope_start`), `rows` (lineage depth first), `nodes` (id, row, `x` at the first research run or else the first trial, `status`, `prediction`, `change`, `reading`), `edges`, `revisions` (a version drawn without its parent, from the latest earlier revision of its strategy ID), `trail` (one segment per stretch where the recommendation stayed on one version, with its judgments), `decisions` (the graph's `approach_change` and `line_decision` events, priority judgments whose `decision` is `approach_change` or `line_decision`, each at the gap after the trial before it, with its kind, time, ref and text), `trials` (each trial with its number, `x`, version and purpose) |
| `progress` | `axis` (the lineage's `scope_start`), `points` (research runs' returns with their trial number and `x`) and `recommended` (the versions the trail passed through) |
| `scatter` | `points` (research runs: annual return, max drawdown, eligibility, status) |
| `table` | `rows`: one per version with its role, status, prediction, first trial, research-run count and the last run's readings |
| `notes` | `items`: plain notes (the graph's `gaps`) |
| `candidate-detail` | `default` (the recommended version; without one, the version of the latest research run, else the first) and `items`: the graph's candidate records (without their source) with `prediction_class` |
| `sources` | `items`: each version's `id`, `parent` (null when it is not in the graph) and `source` (null when the graph holds none), by id |

`status` is one of `recommended`, `masked`, `interrupted` (no run, and its latest research replay was sealed
interrupted or as a host failure), `precheck_failed`, `unrun`, `ran`; it carries no verdict, since the closing rule's
development gate moves with every overlapping trial until the line closes and the page reads it from `research multiple-testing`. `prediction` is one
of `held`, `failed`, `mixed`, `none`.

## Renderer

The page reads the graph through the view model alone. `research_graph/render.py` builds it from [`web/`](web/) (React, its own
npm toolchain), laid out like an IntelliJ IDE with the Islands theme, following the design rules in
[`docs/plans/research-graph-design-spec.zh.md`](../docs/plans/research-graph-design-spec.zh.md) and, for the Runs page,
[`docs/plans/ide-runs-page-design.zh.md`](../docs/plans/ide-runs-page-design.zh.md).

- The tool windows and their shortcuts are in `web/src/shell/toolWindows.ts`, every command and key in
  `web/src/shell/commands.ts`; `⌘K` lists them on the page.
- `#<version>` in the address opens on that version and follows the selection; a notice says so when the line does not hold it.
- Details and Trades follow the stage the page shows: the backtest (the version's last research run with economic evidence) or a
  paper run. On the lineage the readings stay the last research run's.
- A new widget type is a renderer in `web/src/widgets/registry.ts` and a tool window in `web/src/shell/toolWindows.ts`.

Without `--dev-assets`, serve builds the page itself when it starts and the files under `web/` (but `scripts/`) differ from the
ones it was built from (`dist/source.sha256`), reinstalling first when the lockfile changed; a build by hand (`npm run build`)
writes no stamp, so serve builds again. It reads the built page once, so a rebuild needs serve restarted.

### Code layout and rules (`web/src`)

| Folder | Holds | May import |
|---|---|---|
| `theme/` | `tokens.css` (the only colour literals: IntelliJ Islands surfaces, four validated data hues and IntelliJ's Python colours), `base.css`, `code.css` (the source view), `roles.ts` (role names, `v()`, `wash()`, `textClass()`) | nothing |
| `lib/` | pure helpers: formatting, guarded storage, key bindings, ranges | nothing |
| `model/` | view types, semantics (roles, predictions, the development gate), the view context, the lineage tree | lib |
| `icons/` | the icon registry (Lucide), `Icon`, `RoleMark`, `PredictionMark` | theme, model |
| `state/` | small atoms: hover linking, focus requests, axis, crosshair, selection (mirrored in `#<version>`), theme, shell | lib, model |
| `ui/` | every control and shared view part (`IconButton`, `Tip`, `DataTable`, `ReadingBadge`, `VersionLine`, ...) | theme, icons, lib, model, state |
| `widgets/` | one renderer per view-model widget type (`registry.ts`) | the above |
| `shell/` | the window: islands, toolbar, status bar, command palette | the above and widgets |

`npm run check` runs `tsc`, `scripts/check-rules.mjs`, `knip` and every web test (`npm test`), and the build refuses to start
when any fails. `check-rules.mjs` holds the rules `tsc` cannot express, each with its reason: the imports of the table above,
colours only in `tokens.css`, controls only in `ui/`, storage only in `lib/storage.ts`, a file at most 20 KiB, and more.

Icons are [Lucide](https://lucide.dev)'s line icons (npm `lucide-static`, version pinned). ISC License, © Lucide Icons
and Contributors; icons derived from Feather are MIT, © Cole Bemis. The licence text and a notice are in
`web/src/icons/`.