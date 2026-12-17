# ide

The trade IDE: a local page onto the research. Its first view is the research graph.

Design rationale and detail once written here: [`docs/plans/ide-readme-rationale-20261214.zh.md`](../docs/plans/ide-readme-rationale-20261214.zh.md).

Draws one research line as a graph. Layout uses the standard library and the service also the product's `shared.http`, checking uses jsonschema;
building the page needs node and npm:

```bash
uv run --frozen python ide/ide.py check GRAPH.json
uv run --frozen python ide/ide.py serve --ledger=PROFILE [--port=8765] [--dev-assets=URL] ...   # --help lists every option
node ide/agent/src/main.ts --product=REPO --ledger=PROFILE [--market=PROFILE] --data=DIR [--host=127.0.0.1] [--port=8766]
node ide/overview/src/main.ts [--host=127.0.0.1] [--port=8768]
```

## Service

`ide.py serve` serves one ledger's graph as a page that follows the ledger (`research_graph/serve.py`, with `product.py` and `hub.py`, the standard
library and `shared.http`). It runs the product's command line (`ledger sql` for the head, `research graph --at=<hash>
--without-comparisons --without-counts` for a graph, `research counts` for its summary's trial counts at each commit
it is served at, `research comparison` for the one version a page opens, under
`/api/comparison?registration=&trial_id=&at=`, `research state --without-image` for the line menu, under
`/api/state?line=&at=`, `research multiple-testing` for the shown backtest's deflated Sharpe range, under
`/api/testing?line=&at=`) and imports no product package but `shared.http`. The page is the web renderer's page: it
reads `/api/view?line=&since=&at=` (200 a view, 202 a state, 503 the failure while no head can be read; a refused
graph reaches the page as an `error` state carrying its refusal, and each later request asks for it again; without
`line` the graph is the only open line's, and when several are open the page lists them as links that add `line`) and
follows `/api/events` (Server-Sent Events: the current state on connect, then `fetching`, `checking`, `queued`,
`computing`, `ready`, `unchanged` or `error`, with a heartbeat every 15 s). A hidden page closes its stream and reads
the view again when shown. While a page without `at` is open the head is read every 5 s. With `--research` (a mirror)
it comes from the mirror's controller, which syncs from DoltHub every 60 s, so no product process runs per read. Only
the first head is waited for: later `/api/view` answers at once with the last view while a head read runs in the
background. A failed refresh is told as `error` over the view a page holds. When the head moves, the page replaces its
view in place and keeps the selected version. Each SSE state identifies the target `ledger_commit` and, when
different, the `available_commit` the page can already display. The graph's own `scope.ledger_commit` and toolbar
remain its actual snapshot; the status bar separately names the background update's target. An explicit `at` always
reads exactly that snapshot. Meanwhile the status bar shows the update's stage beside a turning ring, or the failure
behind a red warning mark, and the old graph stays. Only the configured Host is served, cross-site requests are
refused and no CORS header is sent.

A browser that takes gzip gets it: JSON answers of 1 KB or more and everything from the paper and overview services,
streams included; the chat's answer stays as it is. The page carries an ETag and is asked for again at each open, so an
unchanged page costs a 304 (`private, no-cache`, as it holds the paper token); every other answer stays `no-store`. The
page's polls stop while it is hidden and read once when it shows again.

With `--agent=URL`, requests under `/api/agent/` go to the chat service (`agent/`, Node 24 running
TypeScript directly; Hono, the Vercel AI SDK and its DeepSeek, OpenAI and Anthropic providers),
streamed back as they arrive; without it the page has no Agent window, and while it does not answer the page
asks again every 30 s while it shows. The chat service keeps
the agents (provider, key, models, last test) in `DIR/agents.json` (mode 0600, never sent back:
the page sees the key's last four characters) and the threads in `DIR/threads/`. An agent is
active once a model passes its test: the key lists models, the model replies, and it calls a tool
and uses the result. Its tools are the product's read-only commands, run as `uv run python -m
cli.main` with `--ledger=PROFILE`; `agent/src/tools.ts` is the list, and the model can do nothing
else. It checks the same Host rule, refuses cross-site and same-site requests and takes
only JSON bodies; the page's server lets an agent write through only with the page's token, as a Paper one. `npm test` and `npm run check` in `agent/`. Design:
[`docs/plans/product-agent-chat-design.zh.md`](../docs/plans/product-agent-chat-design.zh.md).

With `--paper=URL`, requests under `/api/paper/` go to the paper daemon (`python -m cli.main paper
serve`, the compose service `paper` on port 8767; `paper/serve.py`), and the page gets paper runs:
▶ and ■ on each version, and the runs' charts, trades, orders and events on the Runs page. A POST there must come from the
page itself (`Sec-Fetch-Site: same-origin`) and carry the token the service generated at start and
put in the page (`X-Trade-Paper-Token`). The daemon reads the runs and their journals; it starts,
stops and seals runs through the command line, and seals runs that ended on their own. Design:
[`docs/plans/paper-trading-design.zh.md`](../docs/plans/paper-trading-design.zh.md).

With `--overview=URL`, GETs under `/api/overview/` go to the market overview service (`overview/`, Node 24 running its
TypeScript directly, no runtime dependencies; started beside serve by the deployment's entrypoint), and the page gets
the Market page, first on the left stripe: the whole Binance USDT perpetual market as a drill-down heatmap, with
Details for the level or the picked coin and the Coins and News tool windows. Any other method there is refused 405.
The service reads the public market data of Binance, Bybit, OKX, Bitget, Gate, Hyperliquid and CoinGecko with no
credential (GET only, except Hyperliquid's read-only `info` query, which that host takes as a POST, plus the
liquidation streams Binance, Bybit and OKX push over public WebSockets), and the headlines of six crypto RSS feeds,
Binance Square and the announcements of Binance, Bybit, OKX and Bithumb, and for the whole market alternative.me,
DefiLlama's stablecoins, Coinbase, Binance spot, Kraken, Upbit and Deribit; it keeps everything in memory, and answers
`/api/overview/health`, `/api/overview/snapshot`, `/api/overview/coin?symbol=` and `/api/overview/news`. `npm test`
and `npm run check` in `overview/`. Design:
[`docs/plans/ide-market-overview.zh.md`](../docs/plans/ide-market-overview.zh.md).

With `--market-import=FILE` (the status file `market follow` writes; in compose the `trade-market-import`
volume, mounted read-only), `/api/market-import` answers that file as it is, read at each request, with
`stale` when the round in progress, else the last one, began over 26 hours ago (`market.follow.check()`'s
rule); 503 without a readable status. The status bar then names the service's state (`Market: caught up`, `waiting`, `lagging`,
`stopped — CODE`), and clicking it lists each kind and contract as the file has them.

The Research line menu lists every line, including closed lines, through `/api/lines?at=<commit>` and the read-only
`line list` command. A live page preloads the current index at startup and follows new head notifications; a page with
an explicit `at` keeps that snapshot's index. A phone draws no graph, so it holds no `/api/view` or `/api/events`: it
reads the index once and follows the head its `/api/readings` answers name, which the service reads itself while no
live page keeps it fresh (and draws nothing for). Each entry shows its window and Open/Closed state. Switching changes
`?line=`, retains an explicit `at`, and drops the previous line's `since` and selected-version fragment. It does not
write a selection to the ledger. Opening the menu also reads the line's `research state` at the drawn commit
(`/api/state`, kept per line and commit): every gate before the next registration, the graph's two until it answers,
and under Review the runs since the last recommendation against `review_every`, with a dot when it is reached.

With `--execution-plane` (the release host's Web) the service serves Paper, Live, `/api/lines`, `/api/readings`, `/api/about`
and `/api/market-import` only: the graph, every read behind it and `/api/market/local` answer 409
`RESEARCH_ON_WORKSTATION`, it mounts no market directory, and the page (its `trade-plane` meta)
follows no graph. It opens on Runs, its toolbar's Version lists each open line's versions (the recommended one first)
for Run paper and Live's launch, and it has no Line-close history page or phone Research tab.

A navigation metadata failure is reported by `/api/lines` without blocking a valid graph.

## Developing the page

`--dev-assets=URL` serves the page from a Vite dev server of `web/` instead of the built page, with hot updates:
`ide.py serve` reads the dev server's `index.html` at each open, puts the same token meta in it as in production,
and forwards every other GET outside `/api/` (modules, styles, Vite's client) and Vite's hot-update WebSocket to it.
The browser opens only the IDE's address, so the page and its API share one origin and Paper, setup and Live
actions pass the same Host, same-origin and token checks as in production. The dev server has no `/api` of its own
and its page carries no token. Both must be on loopback: serve refuses `--dev-assets` off loopback or with a
`--host` that is not. `npm run dev` listens on `127.0.0.1:5173` only (`strictPort`, so another server on that port
stops it rather than moving it).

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
| Contract | `graph.json` → problems | the shape of a graph | `research_graph/contract.py`, `schema/graph.schema.json` |
| Layout | `graph.json` → `view.json` | what to draw and where, in research units | `research_graph/layout.py` |
| Render | `view.json` → page | pixels, colours, labels, interaction | `research_graph/render.py`, `web/` |

Stages hand over only through these documents, so each can be replaced alone.

## Graph (`research-graph@4`)

One research line from one source: the line and its targets, candidate versions with parent,
change, complete strategy source, duties, hypothesis, predictions and outcomes, registration, control, trials with
readings and eligibility, comparison, source reviews, interpretation and status; timed events
(judgments, a priority judgment recording a change of approach or a line decision as its own kind, line changes,
eligibility changes); and `gaps`. It holds no conversation or host state.
Unknown values are null. The schema is authoritative.

## View model (`research-graph-view`)

Served by `/api/view`: a manifest (`line`, `targets`) and `widgets`, one per `type`. Each widget is
self-contained, so each can be drawn, cached or sent on its own; where it goes and its title are the page's.
Positions are in research units, never pixels.

| Type | Content |
|---|---|
| `summary` | the current recommendation, its reading against the targets, how many research runs and recommendation judgments it has held through, version and run counts, masked runs |
| `lineage` | `targets`, `axis` (positions: the line's n-th trial at n, other lines' trials taking no room; `max`, `scope_start`), `rows` (lineage depth first), `nodes` (id, row, `x` at the first research run or else the first trial, `status`, `prediction`, `change`, `reading`), `edges`, `revisions` (a version drawn without its parent, from the latest earlier revision of its strategy ID), `trail` (one segment per stretch where the recommendation stayed on one version, with its judgments), `decisions` (the graph's `approach_change` and `line_decision` events, priority judgments opening `Change of approach.` or `Line decision.`, each at the gap after the trial before it, with its kind, time, ref and text), `trials` (each trial with its number, `x`, version and purpose) |
| `progress` | `targets`, `axis` (the lineage's `scope_start`), `points` (research runs' returns with their trial number and `x`) and `recommended` (the versions the trail passed through) |
| `scatter` | `targets` and `points` (research runs: annual return, max drawdown, eligibility, status) |
| `table` | `targets` and `rows`: one per version with its role, status, prediction, first trial, research-run count and the last run's readings |
| `notes` | `items`: plain notes (the graph's `gaps`) |
| `candidate-detail` | `default` (the recommended version; without one, the version of the latest research run, else the first) and `items`: the graph's candidate records (without their source) with `prediction_class` |
| `sources` | `items`: each version's `id`, `parent` (null when it is not in the graph) and `source` (null when the graph holds none), by id |

`status` is one of `recommended`, `meets_targets`, `below_targets`, `undecided` (the line lacks one of its two
targets, or the run its drawdown, so it is not judged), `masked`, `interrupted` (no run, and its
latest research replay was sealed interrupted or as a host failure), `precheck_failed`, `unrun`; `prediction` one of `held`, `failed`, `mixed`, `none`. A new kind of chart is a new widget
type, which the page draws by its own renderer.

## Renderer

The page reads nothing but the view model. `research_graph/render.py` builds the page (index.html and the hashed files
under `assets/` it names, kept for good by the browser) from [`web/`](web/) (React, React Flow, Tailwind, Radix
primitives, TanStack Table, visx, cmdk, CodeMirror; its own npm toolchain), laid out like an IntelliJ IDE with the
Islands theme, following the design rules in
[`docs/plans/research-graph-design-spec.zh.md`](../docs/plans/research-graph-design-spec.zh.md). The lineage is one
figure on the trial axis at a fixed scale: a canvas that pans but never zooms, with each version's role shown by its
mark's shape and parent-to-child lines drawn as git graphs draw them; a ruler above numbers every trial and marks
between trials each decision the Agent made for the user (a hollow diamond for a change of approach, a solid one for a
line decision, its judgment on hover). In Annual return vs drawdown, where runs crowd, the wheel zooms in around the
pointer, a drag pans and a double-click (or Reset zoom) shows them all again. Tab reaches either chart and the arrow
keys step from run to run (Enter selects, Escape lets go). The main toolbar carries IntelliJ-style widgets (Research
line, Ledger commit and Recommended, whose menu lists every version the recommendation rested on), the
recommendation's readout, search and settings (theme, layout reset); the status bar shows the path to the selected
version (line › ancestors › version, each clickable) and the version under the pointer. As in IntelliJ, a stripe on
each side opens tool windows, one per side: Versions (the versions as a tree by lineage) and Sources (one
`<version>.py` file per version, a strategy with several revisions a folder of them) on the left, Details (the
selected version as cards in groups) on the right, and Progress (research-run returns as bars from zero on the
canvas's x), Annual return vs drawdown (the scatter with the non-dominated frontier), Version table, Data gaps and
Trades (`⌥9`, the paper run's trades, events, exceptions and comparison) at the bottom, switched by the stripe as on
the sides; each island has the same header with its actions (locate, expand all, collapse all, hide). Served with a
chat service, the right side also has Agent (`⌥0`): the open thread, the saved chats and the agents with their tests.
`⌥0`–`⌥7` and `⌥9` toggle the tool windows, `⌘B` and `⌘J` the right and bottom sides, `⇧Esc` hides the active one.
Runs (`⌥8`, the third left stripe button, one of the three at a time) closes the left tool window and turns the editor
into the Runs page of the selected version (design: `docs/plans/ide-runs-page-design.zh.md`): its paper runs as one
chart (`[` and `]` once the chart has the focus show another run's stretch, `F` fits the view to it and `⇧F` to all),
the run picked in the toolbar's run menu (every run by version; runs naming no version of this line under
Unattributed) after the line and ledger widgets, with ■ or ▶, the run's equity, return and state, and its delete.
Details and Trades follow the stage the page shows, the backtest (the version's last research run with economic
evidence) or a paper run: Details names it over its readings (a paper run's with its targets under them) and adds its
Performance group, on both pages; on the lineage the readings stay the last research run's. The first time it shows,
the page opens Details and Trades. Hovering any mark highlights its version everywhere; `⌘K` jumps to a version or
runs a command; `Home` goes back to the start of the axis; `#<version>` in the address opens on that version and
follows the selection; when the line does not hold that version, a notice says so and what the page shows instead. The
editor follows the left tool window last chosen: with Versions it shows the lineage, with Sources the open file, one
at a time and without tabs, under a header naming it. Double-clicking a version anywhere (canvas, Versions, Sources,
or Enter in Sources), or Open source in its context menu, switches the left side to Sources and opens the version's
source in place of the open one: read-only Python in CodeMirror. Compare with parent in the header is a toggle: while
on, the file shows as its unified diff against its parent's source, and it stays on as other versions open.
Right-clicking a version anywhere (canvas, trees, table) offers Locate in graph (back to Versions and the lineage),
Show in details, Open source, Open runs, Copy version name and Copy link (the page's address, with the line and the
version). Tool-window sides, sizes and the theme are kept in browser storage when it is available. Without
`--dev-assets`, serve builds the page itself when it starts and the files under `web/` (tests included) differ from
the ones it was built from (`dist/source.sha256`), reinstalling first when the lockfile differs from the one
`node_modules` was installed from; a build by hand (`npm run build`) writes neither stamp, so serve builds again. It
reads the built page once, so a rebuild needs serve restarted. The page needs JavaScript, so it opens in a browser. A
new widget type is a renderer in `web/src/widgets/registry.ts` and a tool window in `web/src/shell/toolWindows.ts`.

### Code layout and rules (`web/src`)

The Details panel's Change and hypothesis and Conclusion headings offer on-demand Chinese translation of What changed,
Hypothesis and Interpretation and decision, displayed beneath their originals. It loads Transformers.js from jsDelivr
only on click; the pinned `onnx-community/translategemma-text-4b-it-ONNX` q4 model downloads about 3.1 GB from Hugging
Face and runs in an inline Web Worker with WebGPU (`web/src/lib/translation.worker.ts`). No text is sent to a
translation service or written to the ledger. Failed requests can be retried.

| Folder | Holds | May import |
|---|---|---|
| `theme/` | `tokens.css` (the only colour literals: IntelliJ Islands surfaces, four validated data hues and IntelliJ's Python colours), `base.css`, `code.css` (the source view), `roles.ts` (role names, `v()`, `wash()`, `textClass()`) | nothing |
| `lib/` | pure helpers: formatting, guarded storage, key bindings, ranges | nothing |
| `model/` | view types, semantics (roles, predictions, targets), the view context, the lineage tree | lib |
| `icons/` | the icon registry (Lucide), `Icon`, `RoleMark`, `PredictionMark` | theme, model |
| `state/` | small atoms: hover linking, focus requests, axis, crosshair, selection (mirrored in `#<version>`), theme, shell | lib, model |
| `ui/` | every control and shared view part (`IconButton`, `Tip`, `DataTable`, `ReadingBadge`, `VersionLine`, ...) | theme, icons, lib, model, state |
| `widgets/` | one renderer per view-model widget type (`registry.ts`) | the above |
| `shell/` | the window: islands, toolbar, status bar, command palette | the above and widgets |

`npm run check` runs `tsc`, the lineage geometry regression tests (`npm test`), and `scripts/check-rules.mjs`, which fails the build on: a colour literal outside
`tokens.css`, `var(--…)` in TypeScript outside `roles.ts` (role classes and `v()` instead), `<svg>` outside icons and the
chart widgets, a `<button>` or colour inline style outside `ui/`, arbitrary `text-[…]`/`rounded-[…]` classes,
storage outside `lib/storage.ts`, an import against the table above, a file over 20 KiB, data hues that differ from
the validated set.

Icons are [Lucide](https://lucide.dev)'s line icons (npm `lucide-static`, version pinned). ISC License, © Lucide Icons
and Contributors; icons derived from Feather are MIT, © Cole Bemis. The licence text and a notice are in
`web/src/icons/`.