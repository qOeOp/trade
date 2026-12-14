# ide

The trade IDE: a local page onto the research. Its first view is the research graph.

Draws one research line as a graph. Layout uses the standard library and the service also the product's `shared.http`, checking uses jsonschema;
building the page needs node and npm:

```bash
uv run --frozen python ide/ide.py check GRAPH.json
uv run --frozen python ide/ide.py serve --ledger=PROFILE [--port=8765] [--dev-assets=URL] ...   # --help lists every option
node ide/agent/src/main.ts --product=REPO --ledger=PROFILE [--market=PROFILE] --data=DIR [--host=127.0.0.1] [--port=8766]
node ide/overview/src/main.ts [--host=127.0.0.1] [--port=8768]
```

## Service

`ide.py serve` serves one ledger's graph as a page that follows the ledger
(`research_graph/serve.py`, the standard library and `shared.http`). It runs the product's command line (`ledger
sql` for the head, `research graph --at=<hash> --without-comparisons --without-counts` for a graph, `research counts` for its summary's
trial counts at each commit it is served at, `research comparison` for the one version a page opens, under `/api/comparison?registration=&trial_id=&at=`, `research state --without-image` for the line menu, under `/api/state?line=&at=`, `research multiple-testing` for the shown backtest's deflated Sharpe range, under `/api/testing?line=&at=`) and imports no product package but `shared.http`. The page keeps a
comparison's answer in the browser, by build and commit. The
page is the web renderer's page: it reads `/api/view?line=&since=&at=` (200 a view,
202 a state, 503 the failure while no head can be read; a refused graph reaches the page as an
`error` state carrying its refusal, and each later request asks for it again; without `line` the graph is the only open line's, and when
several are open the page lists them as links that add `line`) and follows `/api/events` (Server-Sent Events: the current
state on connect, then `fetching`, `checking`, `queued`, `computing`, `ready`, `unchanged` or `error`, with a heartbeat every
15 s). A hidden page closes its stream and reads the view again when shown. While a page without `at` is open the head is read every 5 s. With `--research` (a mirror) it comes from the mirror's controller, which syncs from DoltHub every 60 s, so no
product process runs per read. Only the first head is waited for:
later `/api/view` answers at once with the last view while a head read runs in the background. A failed
refresh is told as `error` over the view a page holds. When the head moves, each open page's graph is
fetched once at the new head, the latest only, and the page replaces its view in place and keeps the
selected version; whatever did not change keeps its object, so a new head that changes nothing redraws
nothing, and a sealed trial's report is read again only when its row in the view changes. A live request naming a line can immediately show its most recently
completed live graph for the same `since` scope while the newest head is queued or computing. Each
SSE state identifies the target `ledger_commit` and, when different, the `available_commit` the page
can already display. Every completed graph can therefore reach the page even if the ledger moves
again during its calculation. The graph's own `scope.ledger_commit` and toolbar remain its actual
snapshot; the status bar separately names the background update's target. Pending requests retain
their scope's place in the queue as their target head is coalesced, so a busy line cannot continually
overtake a newly selected one. An explicit `at` always reads exactly that snapshot; an unnamed default
does not borrow a graph from an older head that may have selected a different line.
Meanwhile the status bar shows the update's stage beside a turning ring,
or the failure behind a red warning mark, and the old graph stays. The
cache holds up to 8 views in memory, preferentially dropping duplicate old versions of a scope before its
last completed live graph; pinned historical renders do not rewind the live fallback. When the head moves and
`research unchanged` says what changed cannot reach a named line's graph, the view it has is kept under the new commit
(`scope.drawn_commit` says where it was drawn), with the trial counts read at that commit, instead of being drawn again:
those counts cover the whole ledger, so they are the one part that moves, and what they refuse refuses that view too. Any doubt draws: a refusal of that check, a
row changed or deleted, a table the check does not know. A page on a named line at the head also keeps the last view in
IndexedDB (32 lines), shows it at once and names it (`have`, `build`) when it asks: from the build that drew it, the
service answers `unchanged` when it still holds and draws when it does not; from another build it is shown until a new
draw replaces it. A refusal or a service that does not answer shows over it. A cold line with no kept graph still needs
one computation. Only the configured Host is served, cross-site requests are refused
and no CORS header is sent.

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

With `--overview=URL`, GETs under `/api/overview/` go to the market overview service (`overview/`,
Node 24 running its TypeScript directly, no runtime dependencies; started beside serve by the
deployment's entrypoint), and the page gets the Market page, first on the left stripe: the whole
Binance USDT perpetual market as a drill-down heatmap (sectors, the larger ones split into sub-sectors,
then coins, the small tail folded into "+N more"), sized by market cap, volume or open interest and
coloured by a price change over 1h to 7d, funding or the open interest's 24h change; Details for the
level or the picked coin (its seven-day line, its open interest, funding and liquidations on each
exchange), the level's liquidations, below a sector or coin the paper runs trading its coins (one opens
on the Runs page), at All the whole market (total cap and Bitcoin's share, USD
stablecoins, Fear & Greed, an altcoin season index, Bitcoin's Coinbase and Korea premiums, and Deribit's
Bitcoin options and DVOL), and the Coins and News tool windows (the week's headlines and
exchange announcements naming the level's coins). Any other method there is refused 405. The service reads the public market data
of Binance, Bybit, OKX, Bitget, Gate, Hyperliquid and CoinGecko with no credential (GET only, except
Hyperliquid's read-only `info` query, which that host takes as a POST, plus the liquidation streams
Binance, Bybit and OKX push over public WebSockets), and the headlines of six crypto RSS feeds, Binance
Square and the announcements of Binance, Bybit, OKX and Bithumb, and for the whole market alternative.me,
DefiLlama's stablecoins, Coinbase, Binance spot, Kraken, Upbit and Deribit; it keeps everything in memory, and answers
`/api/overview/health`, `/api/overview/snapshot`, `/api/overview/coin?symbol=` and `/api/overview/news`.
`npm test` and `npm run check` in `overview/`. Design:
[`docs/plans/ide-market-overview.zh.md`](../docs/plans/ide-market-overview.zh.md).

With `--market-import=FILE` (the status file `market follow` writes; in compose the `trade-market-import`
volume, mounted read-only), `/api/market-import` answers that file as it is, read at each request, with
`stale` when the round in progress, else the last one, began over 26 hours ago (`market.follow.check()`'s
rule); 503 without a readable status. The status bar then names the service's state (`Market: caught up`, `waiting`, `lagging`,
`stopped — CODE`), and clicking it lists each kind and contract as the file has them.

The Research line menu lists every line, including closed lines, through `/api/lines?at=<commit>`
and the read-only `line list` command. A live page preloads the current index at startup and follows
new head notifications; a page with an explicit `at` keeps that snapshot's index. A phone draws no graph, so it
holds no `/api/view` or `/api/events`: it reads the index once and follows the head its `/api/readings` answers name,
which the service reads itself while no live page keeps it fresh (and draws nothing for). The toolbar keeps
the loaded choices while a newer index is fetched, so opening the menu performs no request and a
refresh never replaces useful choices with an empty loading state. Each entry shows its
window and Open/Closed state. Switching changes `?line=`, retains an explicit `at`, and drops the
previous line's `since` and selected-version fragment. It does not write a selection to the ledger.
Opening the menu also reads the line's `research state` at the drawn commit (`/api/state`, kept per line and
commit): every gate before the next registration, the graph's two until it answers, and under Review the runs since
the last recommendation against `review_every`, with a dot when it is reached.

With `--execution-plane` (the release host's Web) the service serves Paper, Live, `/api/lines`, `/api/readings`, `/api/about`
and `/api/market-import` only: the graph, every read behind it and `/api/market/local` answer 409
`RESEARCH_ON_WORKSTATION`, it mounts no market directory, and the page (its `trade-plane` meta)
follows no graph. It opens on Runs, its toolbar's Version lists each open line's versions (the recommended one first)
for Run paper and Live's launch, and it has no Line-close history page or phone Research tab.

The service warms the line index before exposing a newly synchronized head, caches up to eight
exact commits, and coalesces concurrent reads of the same commit into one product call. A navigation
metadata failure is reported by `/api/lines` without blocking a valid graph.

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

The page reads nothing but the view model. `research_graph/render.py` builds the page (index.html and the hashed files under `assets/` it names, kept for good by the browser) from [`web/`](web/) (React, React Flow, Tailwind, Radix
primitives, TanStack Table, visx, cmdk, CodeMirror; PP Supply Mono from `web/fonts/` for every Latin letter and digit, Inter's Latin subset for the few symbols it lacks,
HarmonyOS Sans SC for Chinese, whose unicode-range slices load from jsDelivr only for the characters on screen
(offline, Chinese falls back to the system face); its own npm
toolchain), laid out like an IntelliJ IDE with the Islands theme: regions are rounded islands 4px apart on the
window frame, following the design rules in
[`docs/plans/research-graph-design-spec.zh.md`](../docs/plans/research-graph-design-spec.zh.md): warm low-chroma
OKLCH neutrals, two heading sizes (18px for the version name, 16px for card groups) in weight 600, one monospace face (Supply) for
letters and digits alike, so a reading's digits, point and % share a height, one shadow for popups, a blue ring for
keyboard focus, and short ease-out motion on hover and tooltips only. The lineage is one figure on the trial axis at a fixed scale: a
canvas that pans but never zooms and only as far as its content (the first drawn version follows the shared
return-axis gutter, and the first row is at its top-left; older prechecks remain in the version's Replays
table and do not open an empty span before the graph; the
last row at its bottom, and on the right no further than the longest-reaching version name, so it never opens on
empty trials; focusing a version centres it only as far as that allows, and opening or closing a side
leaves the canvas where it is), with each version's role shown by its mark's shape, parent-to-child
lines drawn as git graphs draw them (recessive, except the selected version's lineage: root to it and on to its
children), no gridlines or row stripes (the ruler gives the trials), the recommendation shown only by its version's mark (its
history is in the Recommended menu), and a version that lost eligibility faded to 40% with no badge and only its mark in red; a ruler above numbers
every trial (the trial where a version sits in the text colour, the rest faint), puts the trials that ran one version on a rounded
tinted block, inverts the trial under the pointer, and marks between trials each decision the Agent made for the user (a hollow
diamond for a change of approach, a solid one for a line decision, its judgment on hover) with a rule down the canvas. Over the canvas the pointer is a crosshair as in
TradingView's magnet mode: faint dashed lines on the nearest trial and version row, sparser near a small reticle, drawn under
the versions and lines. The charts follow the design spec: solid hairline gridlines along the value axis only, no tick marks,
a dotted line only for the crosshair (target lines are solid), grey data with colour kept for what the chart is about,
labels in text colours (a coloured mark beside them gives identity), headroom above the data and readouts as pills on
the axes that the tick labels make way for; each chart's SVG is layered in named groups (plot bands, grid, series, plot
lines, axis labels) in paint order. In Progress bars fill 70% of a trial (at most 24px), flat, rounded only at their far
end, under a thin solid target line; the crosshair's trial is a shaded column behind the
bars, and the hovered run's return is read out on the value axis. In Annual return vs drawdown the dominated runs
are light grey, the frontier a blue line with its ends and the recommendation named above their points, the corner
meeting both targets a green band, its thresholds stated in the legend (no axis titles on either chart: the panel names them), and the selected version's runs filled bright yellow above every other point; where runs crowd, the wheel zooms in around the pointer, a drag
pans and a double-click (or Reset zoom) shows them all again. Hovering a mark dims every other
version mark to 30% (the light grey bars to 55%); Tab reaches either chart and the arrow keys step from run to run (Enter selects, Escape lets go).
Reading badges
are as wide as their numbers, with the same padding to the edges and to the divider. The main toolbar carries IntelliJ-style
widgets (Research line, Ledger commit and Recommended, whose menu lists every version the recommendation rested on), the
recommendation's readout, search and settings (theme, layout reset), its controls the size of the stripe buttons and its ends
in line with them; the status bar shows the path to the selected
version (line › ancestors › version, each clickable; the middle of a long path folds into a … step whose menu lists
it) and the version under the pointer. The editor keeps at least 45% of the width, so a narrower window shrinks the
sides first. As in IntelliJ, a stripe on each side opens tool windows, one per side:
Versions (the versions as a tree by lineage) and Sources (one `<version>.py` file per version, a strategy with several
revisions a folder of them) on the left, Details (the selected version as cards in groups: long text in paragraphs and
lists, folded to its first paragraph or sentence with the rest behind Show more, a registration as a chip cut in the middle that copies on click) on the right, and
Progress (research-run returns as bars from zero on the canvas's x), Annual return vs drawdown (the scatter with the non-dominated
frontier), Version table, Data gaps and Trades (`⌥9`, the paper run's trades, events, exceptions and comparison) at the bottom, switched by the stripe as on the sides; each island has the same header with its actions (locate, expand
all, collapse all, hide). Served with a chat service, the right side also has Agent (`⌥0`): the open
thread with answers written as they stream, each under the model that wrote it, product commands as
foldable cards with their JSON and known versions as links; the saved chats; and the agents with
their tests. `⌥0`–`⌥7` and `⌥9` toggle the tool windows, `⌘B` and `⌘J` the right and bottom sides, `⇧Esc` hides the
active one. Runs (`⌥8`, the third left stripe button, one of the three at a time) closes the left tool window and turns
the editor into the Runs page of the selected version (design: `docs/plans/ide-runs-page-design.zh.md`): its paper
runs as one chart, each chain of runs a stretch after the one before it (the time between them taking no room, its
equity carrying on), the picked run's stretch shown (its name in the text colour; a click on another's name, or `[`
and `]` once the chart has the focus, shows that one, `F` fits the view to it and `⇧F` to all), the run picked in the toolbar's run menu (every run by version; runs naming no version of this line under
Unattributed) after the line and ledger widgets, with ■ or ▶, the run's equity, return and state, and its delete.
Details and Trades follow the stage the page shows, the backtest (the version's last research run with economic
evidence) or a paper run: Details names it over its readings (a paper run's with its targets under them) and adds its
Performance group (trades, by contract, trade stats, the calendar, profit and loss; a backtest's also its net by closing order,
its annual return's interval and deflated Sharpe range, its costs and its fills' shares of their minute's volume), on both pages; on the lineage the
readings stay the last research run's. The first time it shows, the page opens Details and Trades. Hovering any mark highlights its version everywhere; `⌘K` jumps to a version or runs a command; `Home` goes
back to the start of the axis; `#<version>` in the address opens on that version and follows the selection; when the line does not hold that version,
a notice says so and what the page shows instead. The editor
follows the left tool window last chosen: with Versions it shows the lineage, with Sources the open file, one at a time
and without tabs, under a header naming it. Double-clicking a version anywhere (canvas, Versions, Sources, or Enter in
Sources), or Open source in its context menu, switches the left side to Sources and opens the version's source in place
of the open one: read-only Python in CodeMirror with line numbers and IntelliJ's syntax colours, the island scrolling it.
Compare with parent in the header is a toggle: while on, the file shows as its unified diff against its parent's source
(deleted lines red and plain, inserted green, long unchanged stretches folded), and it stays on as other versions open. Right-clicking a version anywhere (canvas, trees, table) offers Locate in graph (back to Versions and the
lineage), Show in details, Open source, Open runs, Copy version name and Copy link (the page's address, with the line and the version). Tool-window sides, sizes
and the theme are kept in browser storage when it is available. Without `--dev-assets`, serve builds
the page itself when it starts and the files under `web/` (tests included) differ from the ones it was
built from (`dist/source.sha256`), reinstalling first when the lockfile differs from the one `node_modules` was
installed from; a build by hand (`npm run build`) writes neither stamp, so serve builds again. It reads the built
page once, so a rebuild needs serve restarted. The page needs
JavaScript, so it opens in a browser. A new widget type is a renderer in `web/src/widgets/registry.ts` and a tool window in
`web/src/shell/toolWindows.ts`.

### Code layout and rules (`web/src`)

The Details panel's Change and hypothesis and Conclusion headings offer on-demand Chinese translation
of What changed, Hypothesis and Interpretation and decision, displayed beneath their originals.
Each group has an independent toggle and cancel action; both share one lazily loaded local model.
It uses TranslateGemma 4B with explicit trading
term meanings in the translation instruction (for example, long means 多头 and short means 空头).
It loads Transformers.js 4.3.2 from jsDelivr only on click; the pinned
`onnx-community/translategemma-text-4b-it-ONNX` q4 model
downloads about 3.1 GB from Hugging Face and runs in an inline Web Worker with WebGPU. Model files
use the library's browser cache. Before loading, the worker automatically removes cached Opus-MT
trial downloads and obsolete TranslateGemma revisions/weight variants, keeping the pinned q4
weights and metadata. It leaves unrelated model/runtime files and other caches alone; storage
access failures do not block translation. This applies only to the current browser origin:
old preview ports, other hostnames and other browser profiles require their own cache cleanup.
No text is sent to a translation service or written to the ledger.
Results show inference time excluding model preparation. Original text stays visible for quality
comparison; failed requests can be retried, and source changes discard stale responses. Long prose
is chunked on word boundaries and translated paragraph by paragraph to retain its structure.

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

Icons are [Lucide](https://lucide.dev)'s line icons (npm `lucide-static`, version pinned), drawn in the text colour
with strokes that draw one pixel wide at every size (2 units at 12px, 1.5 at 16px, 1.2 at 20px). ISC License, © Lucide Icons and Contributors; icons derived from Feather are MIT,
© Cole Bemis. The licence text and a notice are in `web/src/icons/`.
