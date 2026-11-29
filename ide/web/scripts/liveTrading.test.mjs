import assert from "node:assert/strict";
import { resolve } from "node:path";
import { test } from "node:test";
import { SourceTextModule } from "node:vm";
import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Tooltip } from "radix-ui";
import { loader, src } from "./load.mjs";

let canvasRun, canvasView, draft = null, environment = "live";
const components = new SourceTextModule(`
  export { LiveCredentialsDialog } from "./widgets/live/LiveCredentialsDialog";
  export { LiveRunReview } from "./widgets/live/LiveRunReview";
  export { LiveFacts } from "./widgets/live/LiveFacts";
  export { LiveNoReply } from "./widgets/live/LiveNoReply";
  export { LiveFrozenPlan } from "./widgets/live/LiveLaunchReview";
  export { LiveRunIdentity } from "./widgets/live/LiveRunIdentity";
  export { LiveRunCanvas } from "./widgets/live/LiveRunCanvas";
  export { CoinChip } from "./ui/CoinMenu";
`, { identifier: resolve(src, "live-component-test.ts") });
await components.link(loader({ stubs: {
  "state/shown": { useShown: () => ({ liveRun: canvasRun, version: null, trial: null }) },
  "state/liveTrading": { useLiveTrading: () => ({ view: canvasView ?? blank, actions: {} }) },
  "state/liveWorkspace": { openLiveCredentials: () => {}, openLiveLaunch: () => {}, showLiveRun: () => {},
    FRESH_DRAFT: { version: null, edits: {}, preparedId: null },
    liveDraft: { get: () => draft, set: (next) => { draft = next; } }, useLiveDraft: () => draft,
    useLiveEnvironment: () => environment, liveEnvironment: { set: (next) => { environment = next; } } },
  "state/paper": { usePaperRuns: () => null, usePaperService: () => "absent", activeRun: () => undefined, startPaper: async () => false, starting: {} },
  "state/shell": { showRunsPage: () => {} },
  "state/market": { useSnapshot: () => null },
  "state/atom": { useAtom: () => ({}) },
  "state/timeZone": { useTimeZone: () => "UTC" },
  "state/stage": { choices: {}, choiceOf: () => ({}), chooseRun: () => {} },
  "model/view": { useView: () => ({ targets: null, widgets: [] }), useWidget: () => undefined },
  "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
  "widgets/runs/RunStages": { RunStages: () => null },
  "widgets/live/LiveChart": { LiveChart: ({ run }) => createElement("div", null, `[chart of ${run.id}]`) },
  "widgets/live/LiveSwitches": { LiveSwitches: ({ view }) => createElement("span", null, `[switch ${view}]`),
    LiveEquity: ({ run }) => createElement("div", null, `[equity of ${run.id}]`) },
  "widgets/paper/ChartSwitches": { GROUP: "" },
  "icons/Icon": { Icon: () => null },
  // SSR has no portal host. Inspect actual dialog contents; browser checks cover the Radix frame.
  "widgets/live/LiveDialogFrame": {
    LiveDialogFrame: ({ open, title, description, notice, children, footer }) => open
      ? createElement(Fragment, null, "[dialog]", title, description, notice, children, footer) : null,
  },
} }).link);
await components.evaluate();
// Inside the tooltip provider App mounts, as IconButton's tooltip needs one.
const render = (name, props) => renderToStaticMarkup(createElement(Tooltip.Provider, null, createElement(components.namespace[name], props)));
const noOp = () => {};
const blank = {
  availability: "unavailable", notice: "The Live service is not connected. No request will be sent.",
  credentials: { live: [], demo: [] }, planFields: [], runs: [], requests: [],
};
const run = {
  id: "run-fixture", candidate: "fixture-strategy@1", sourceHash: "a".repeat(64), entryClass: "FixtureStrategy",
  runtimeDigest: `sha256:${"b".repeat(64)}`, symbols: ["BTCUSDT"], config: [{ label: "Entry quantity", value: "0.001000000000000001" }],
  host: [{ label: "Container", value: "Running" }], execution: [{ label: "Admission", value: null }],
  account: [], ending: [{ label: "Venue flat", value: null }], evidence: [], accountCheck: null, observedNs: { account: null, terminal: null },
};
const wizard = (view, actions = {}) => render("LiveRunReview", { runId: run.id, open: true, close: noOp, view, actions });

test("unconnected dialog writes stay disabled and credential saving never implies account verification", () => {
  const credentials = render("LiveCredentialsDialog", { view: blank, actions: {}, close: noOp });
  assert.match(credentials, /No request will be sent/);
  assert.match(credentials, /does not connect to the exchange or check the account/);
  assert.equal((credentials.match(/type="password"/g) ?? []).length, 3);  // API key, API secret, Telegram bot token
  for (const control of credentials.matchAll(/<(?:input|button)\b[^>]*>/g)) {
    if (control[0].startsWith("<input") || control[0].includes('type="submit"')) assert.match(control[0], / disabled=""/);
  }
  const html = wizard({ ...blank, runs: [run] });
  for (const label of ["Check account", "Request stop…"]) assert.match(html, new RegExp(`<button[^>]* disabled=""[^>]*>${label}</button>`));
  assert.doesNotMatch(html, /Start live/, "no dialog starts a run");
});

test("the notifications panel shows status, never a token, and offers test and remove only once a bot is saved", () => {
  const off = render("LiveCredentialsDialog", { view: { ...blank, notify: { configured: false, lastSentNs: null, lastError: null, dropped: 0 } },
    actions: { saveNotify: async () => null, testNotify: async () => null, removeNotify: async () => null }, close: noOp });
  assert.match(off, /Telegram.*Off/);
  assert.match(off, /Create a bot with @BotFather, send it any message/);
  for (const label of ["Send test", "Remove"]) assert.match(off, new RegExp(`<button[^>]* disabled=""[^>]*>${label}</button>`));
  const on = render("LiveCredentialsDialog", { view: { ...blank, notify: { configured: true, lastSentNs: "1794000000000000000",
    lastError: { code: "network", atNs: "1794000060000000000" }, dropped: 2 } },
    actions: { saveNotify: async () => null, testNotify: async () => null, removeNotify: async () => null }, close: noOp });
  assert.match(on, /On · bound to your private chat/);
  assert.match(on, /network · /);
  assert.match(on, /2 messages/);
  for (const label of ["Send test", "Remove"]) assert.match(on, new RegExp(`<button(?![^>]* disabled="")[^>]*>${label}</button>`));
  const unknown = render("LiveCredentialsDialog", { view: blank, actions: {}, close: noOp });
  assert.match(unknown, /Unavailable while Live does not answer/);
});

test("a command with no reply shows what Live reads now and offers only Send again", () => {
  const view = { ...blank, runs: [{ ...run, hostState: "running", running: true }],
    credentials: { live: [{ ref: "abcdef0123456789abcdef0123456789", savedAt: null, selected: true, available: true, runIds: [] }], demo: [] } };
  const start = render("LiveNoReply", { view, resend: noOp, request: { request_id: "web-start", action: "start", target: { run_id: run.id }, outcome: "no_reply" } });
  assert.match(start, /Live start · No reply received/);
  assert.match(start, /This run · Running/);
  assert.match(start, /<button(?![^>]* disabled="")[^>]*>Send again<\/button>/);
  assert.match(start, /at most once/);
  assert.doesNotMatch(start, /Resolve|Request details|web-start/);
  const save = render("LiveNoReply", { view, request: { request_id: "web-save", action: "credential_save", target: {}, outcome: "no_reply" } });
  assert.match(save, /Key save · No reply received/);
  assert.match(save, /Live key · abcdef012345 · Demo key · none selected/);
  assert.match(save, /<button[^>]* disabled=""[^>]*>Send again<\/button>/, "no resend action: the button is off");
  const gone = render("LiveNoReply", { view: blank, resend: noOp, request: { request_id: "web-prep", action: "prepare", target: { run_id: "web-unknown" }, outcome: "no_reply" } });
  assert.match(gone, /Live lists no such run/);
});

test("review uses the run-bound credential relation, exact decimal text and the frozen contracts", () => {
  const selected = { ref: "selected-but-unbound", savedAt: null, selected: true, available: true, runIds: [] };
  const bound = { ref: "original-bound-version", savedAt: "1000000000", selected: false, available: false, runIds: [run.id] };
  const html = render("LiveFrozenPlan", { run, credentials: [selected, bound] });
  assert.match(html, /Contracts<\/dt><dd[^>]*>BTCUSDT/);
  assert.doesNotMatch(html, /Purpose/);
  assert.match(html, /0\.001000000000000001/);
  assert.match(html, /Bound credential<\/dt><dd[^>]*>original/);
  assert.match(html, /1970-01-01 00:00:01\.000 UTC/);
  assert.match(html, /Local copy<\/dt><dd[^>]*>Unavailable/);
  assert.doesNotMatch(html, /selected-but-unbound/);
  assert.match(render("LiveFrozenPlan", { run, credentials: [selected] }), /Bound credential<\/dt><dd[^>]*>Unknown/);
  assert.match(render("LiveFacts", { title: "Native completion", facts: run.execution }), /Admission<\/dt><dd[^>]*><span class="text-fg-ghost">-</);
  assert.match(render("LiveFacts", { title: "Account observation", facts: [] }), /No observation received/);
});

test("a prepared run's review shows its account check and starts nothing", () => {
  const html = wizard({ ...blank, runs: [run] }, { start: noOp });
  assert.match(html, /No account-check result/);
  assert.doesNotMatch(html, /Start live|Confirm: real orders/);
  assert.match(html, /A run starts from the Live page/);
  const unavailable = wizard({ ...blank, runs: [{ ...run, accountCheck: { state: "passed", readAt: null } }] });
  assert.match(unavailable, /Last account check passed/);
  assert.match(unavailable, /Starting is currently unavailable/);
});

test("the current run and its review expose the full copyable identity without expanding details", () => {
  canvasRun = { ...run, id: "web-0123456789abcdef012", hostState: "running", host: [{ label: "Mode", value: "run" }] };
  for (const html of [render("LiveRunCanvas", {}), render("LiveRunIdentity", { run: canvasRun }),
    render("LiveRunReview", { runId: canvasRun.id, open: true, close: noOp,
      view: { ...blank, runs: [canvasRun] }, actions: {} })]) {
    const visible = html.replace(/<details\b[\s\S]*?<\/details>/g, "");
    assert.match(visible, /<code[^>]*>web-0123456789abcdef012<\/code>/);
    assert.match(visible, /aria-label="Copy run ID"/);
    assert.match(visible, /Status<\/dt><dd[^>]*><span[^>]*><span[^>]*>running/);
    assert.match(visible, /Phase<\/dt><dd[^>]*>Live execution/);
  }
});

test("a held run's failed stop check is red and short: no paragraph, a Stop check fact and the contract's own tag; covered holds keep their look", () => {
  const body = "has a position with NO STOP at Binance: BTCUSDT LONG 0.002 (stops 0). Nothing will close it: the run only observes while it holds. Close it or place a stop at Binance now.";
  const gap = { symbol: "BTCUSDT", side: "LONG", position: "0.002", stops: "0" };
  const held = { ...run, id: "web-held", hostState: "running", host: [{ label: "Mode", value: "run" }],
    heldNotice: `This run ${body}`, heldAlert: { word: "Holding, no stop", tone: "fail", body, gaps: [gap], note: null } };
  canvasRun = held;
  const page = render("LiveRunCanvas", {});
  assert.doesNotMatch(page, /<p role="status" class="text-dense text-(fail|misses)-fg"/, "no block of text above the chart");
  assert.match(page, /Status<\/dt><dd[^>]*><span class="inline-flex items-center gap-1"><span class="font-semibold text-fail-fg">Holding, no stop<\/span><\/span>/);
  // The long sentence is the info icon's, read whole by a screen reader and shown in its tooltip.
  assert.match(page, /Stop check<\/dt><dd[^>]*><span class="inline-flex items-center gap-1"><span class="text-fail-fg">BTCUSDT LONG 0\.002 · stops 0<\/span><span role="img" tabindex="0" aria-label="What the check found: This run has a position with NO STOP at Binance[^"]*Close it or place a stop at Binance now\."/);
  const note = { ...held, heldAlert: { ...held.heldAlert, word: "Holding, cancelling entries", tone: "misses", gaps: [], note: "cancelling 1 inherited entry order(s)" } };
  assert.match(render("LiveRunIdentity", { run: note, operation: true }), /Stop check<\/dt><dd[^>]*><span[^>]*><span class="text-misses-fg">cancelling 1 inherited entry order\(s\)<\/span>/);
  // The contract's capsule says it too, in the failure hue, beside its side.
  const chip = render("CoinChip", { coin: { symbol: "BTCUSDT", side: "LONG", warn: "No stop" } });
  assert.match(chip, />LONG<\/span><span class="text-small font-medium text-fail-fg">No stop<\/span>/);
  assert.doesNotMatch(render("CoinChip", { coin: { symbol: "BTCUSDT", side: "LONG" } }), /No stop/);
  assert.match(render("CoinChip", { coin: { symbol: "1000PEPEUSDT", side: null } }), /logos\/PEPE\.png".*>1000PEPEUSDT</);
  // Stops all in place: the amber paragraph and the plain host state it has had.
  canvasRun = { ...held, heldAlert: null, heldNotice: "This run holds only positions that have their stop at Binance" };
  assert.doesNotMatch(render("LiveRunCanvas", {}), /<p role="status" class="text-dense text-misses-fg"/, "the hold's explanation is an info icon, not a paragraph");
  assert.match(render("LiveRunIdentity", { run: canvasRun, operation: true }), /Status<\/dt><dd[^>]*><span class="inline-flex items-center gap-1"><span class="inline-block first-letter:uppercase">running<\/span><span role="img" tabindex="0" aria-label="This run holds an inherited position: This run holds only positions/);
  assert.doesNotMatch(render("LiveRunIdentity", { run: canvasRun, operation: true }), /Stop check/);
  assert.doesNotMatch(render("LiveRunIdentity", { run: { ...canvasRun, heldNotice: null }, operation: true }), /role="img"/, "a run that does not hold has no hold note");
});

test("executed and reconciled runs show observation review instead of preparation controls", () => {
  for (const [mode, state] of [["run", "running"], ["run", "clean_stopped"], ["run", "unresolved"], ["reconcile", "running"], ["reconcile", "reconciled_flat"]]) {
    const ended = state.endsWith("_stopped") || state.endsWith("_flat");
    const observed = { ...run, ended, hostState: state, host: [{ label: "Mode", value: mode }],
      account: [{ label: "USDT available", value: "73.4001" }], execution: [{ label: "Native terminal", value: null }] };
    const html = wizard({ ...blank, runs: [observed] }, { start: noOp, preflight: noOp, stop: noOp, refresh: noOp });
    assert.match(html, /Review live run/);
    assert.match(html, /73\.4001/);
    assert.match(html, /Native completion/);
    assert.match(html, /Stopping and custody/);
    assert.match(html, /Host state alone does not confirm a fill, completion or a flat account/);
    // An ended run has nothing to stop; observations can still be refreshed.
    for (const [label, off] of [["Refresh observations", false], ["Request stop…", ended]]) {
      const button = html.match(new RegExp(`<button[^>]*>${label}</button>`))?.[0];
      assert.ok(button);
      assert.equal(/ disabled=""/.test(button), off, `${label} on ${state}`);
    }
    assert.doesNotMatch(html, /New live run steps|Start live|>Check account<|No account-check result|then choose when to start/);
  }
});

test("the candidate stays in the review header while the frozen plan is collapsed", () => {
  const observed = { ...run, hostState: "running", host: [{ label: "Mode", value: "run" }] };
  const html = wizard({ ...blank, runs: [observed] });
  const header = html.match(/<header\b[^>]*>[\s\S]*?<\/header>/)?.[0];
  assert.ok(header);
  assert.match(header, /fixture-strategy@1/);
  assert.doesNotMatch(header, /\bhidden\b|aria-hidden="true"|<details\b/);
  assert.match(html, /<button[^>]*aria-expanded="false"[^>]*>[\s\S]*?Frozen plan[\s\S]*?<\/button>/);
  assert.doesNotMatch(html, /Bound credential version/, "the real collapsed plan's contents are not rendered");
});

test("prepared runs and all preflight phases keep Check account in review, never a start", () => {
  for (const [mode, state] of [[null, "prepared"], ["preflight", "running"], ["preflight", "preflight_failed"], ["preflight", "preflight_complete"]]) {
    const prepared = { ...run, hostState: state, host: [{ label: "Mode", value: mode }] };
    const html = wizard({ ...blank, runs: [prepared] }, { start: noOp, preflight: noOp });
    const button = html.match(/<button[^>]*>Check account<\/button>/)?.[0];
    assert.ok(button);
    assert.doesNotMatch(button, / disabled=""/);
    assert.doesNotMatch(html, /Start live/);
  }
});

test("run review preserves action availability and names phases without inventing observations", () => {
  for (const [mode, label] of [["run", "Live execution"], ["reconcile", "Reconciliation"]]) {
    const observed = { ...run, hostState: null, host: [{ label: "Mode", value: mode }] };
    const html = wizard({ ...blank, runs: [observed] });
    assert.match(html, new RegExp(`Phase</dt><dd[^>]*>${label}`));
    assert.match(html, /Status<\/dt><dd[^>]*><span[^>]*><span[^>]*>Unknown/);
    assert.match(html, /No observation received/);
    for (const action of ["Refresh observations", "Request stop…"]) assert.match(html, new RegExp(`<button[^>]* disabled=""[^>]*>${action}</button>`));
  }
});

test("with no live run selected the Live canvas is the three-column launch page, kept while it holds a draft", () => {
  const ready = { ...blank, availability: "ready", notice: null, reason: null };
  canvasRun = null;
  try {
    canvasView = ready;
    const first = render("LiveRunCanvas", {});
    assert.doesNotMatch(first, /\[dialog\]|New live run…|Choose a retained run/);
    for (const title of ["Strategy", "Account", "Limits &amp; start"]) assert.match(first, new RegExp(`<section aria-label="${title}"`));
    assert.match(first, /<button[^>]* disabled=""[^>]*>Start live run<\/button>/, "start waits for every row");
    assert.match(first, /Waiting on Strategy, Account and Limits &amp; start</, "the line names the columns still waiting");
    assert.match(first, /Select a version in the research graph/, "with no version selected there is no candidate");
    canvasView = { ...ready, runs: [run] };
    assert.match(render("LiveRunCanvas", {}), /aria-label="New live run"/, "retained runs, none selected, still show the page");
    canvasRun = run;
    const shown = render("LiveRunCanvas", {});
    assert.doesNotMatch(shown, /aria-label="New live run"/, "a selected run shows that run");
    assert.match(shown, /\[switch coins\].*\[chart of run-fixture\]/s, "a run with no minute results opens on its contract");
    canvasRun = { ...run, equity: { budget: 100, minutes: [[60, 99.5]] } };
    assert.match(render("LiveRunCanvas", {}), /\[switch equity\].*\[equity of run-fixture\]/s, "one with them opens on its account");
    draft = { version: null, edits: {}, preparedId: run.id };
    canvasRun = run;
    assert.match(render("LiveRunCanvas", {}), /aria-label="New live run"/, "the run it prepared, once shown, does not take the page away");
    draft = { ...draft, version: "another-version@1" };
    assert.doesNotMatch(render("LiveRunCanvas", {}), /aria-label="New live run"/, "a draft begun on another version does not take this one");
    canvasView = blank; canvasRun = null; draft = null;
    const closed = render("LiveRunCanvas", {});
    assert.match(closed, /aria-label="New live run"/, "where Live cannot take a run the page is still drawn");
    assert.match(closed, /Live is not answering for this IDE/);
    assert.doesNotMatch(closed, /LIVE_[A-Z_]+/, "no refusal code on the page");
  } finally { canvasView = undefined; canvasRun = undefined; draft = null; }
});

test("a fresh Live canvas selects candles until at least one equity minute is known", () => {
  try {
    canvasView = { ...blank, availability: "ready", notice: null };
    for (const equity of [undefined, null, { budget: 100, minutes: [] }, { budget: 100, minutes: [[60, null], [120, null]] }]) {
      canvasRun = { ...run, equity };
      assert.match(render("LiveRunCanvas", {}), /\[switch coins\].*\[chart of run-fixture\]/s,
        "absent, empty and unknown-only results must leave the contract chart visible on refresh");
    }
    for (const minutes of [[[60, 0]], [[60, null], [120, 99.5]]]) {
      canvasRun = { ...run, equity: { budget: 100, minutes } };
      assert.match(render("LiveRunCanvas", {}), /\[switch equity\].*\[equity of run-fixture\]/s,
        "zero is a known value, and unknown minutes do not hide a known value");
    }
  } finally { canvasView = undefined; canvasRun = undefined; draft = null; }
});

test("a shown Live run lists what its native events leave held and working, and offers New run beside Request stop…", () => {
  const ns = (ms) => String(BigInt(ms) * 1_000_000n), T = Date.UTC(2026, 10, 11);
  const row = (type, ms, extra) => ({ event_type: type, ts_event: ns(ms), observed_ns: ns(ms), event_ref: { source: "native", cursor: `${type}:${ms}` },
    instrument_id: "BTCUSDT-PERP.BINANCE", ...extra });
  try {
    canvasView = { ...blank, availability: "ready", notice: null };
    canvasRun = { ...run, running: true, hostState: "running",
      orders: [row("OrderAccepted", T, { client_order_id: "S-1", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "75880.0", quantity: "0.002" })],
      positions: [row("PositionOpened", T, { position_id: "P-1", side: "SHORT", signed_qty: "-0.002", avg_px_open: "74652.3" })] };
    const html = render("LiveRunCanvas", {});
    assert.match(html, /Positions.*BTCUSDT.*Short.*0\.002 @ 74,652\.3.* · SL <\/span>75,880.*Open orders.*None/s,
      "the protective stop is shown on its position, not again among the open orders");
    assert.match(html, />New run<\/button>.*>Request stop…<\/button>/s);
    assert.doesNotMatch(html, /Confirm stop|Stop this Live run/, "nothing is armed before the first click");
    canvasRun = { ...canvasRun, orders: [...canvasRun.orders, row("OrderAccepted", T, { client_order_id: "S-2", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "77000.0", quantity: "0.001" })] };
    assert.match(render("LiveRunCanvas", {}), / · SL <\/span>75,880 \/ 77,000.*Open orders.*None/s, "every working protective stop's trigger, not only the first");
    const entry = row("OrderAccepted", T, { client_order_id: "E-2", order_side: "SELL", order_type: "LIMIT", price: "76000.0", quantity: "0.001" });
    canvasRun = { ...canvasRun, orders: [entry] };
    const bare = render("LiveRunCanvas", {});
    assert.match(bare, /SL <\/span><span class="text-misses-fg">No stop<\/span>/, "a running position without a stop is flagged before any check");
    assert.match(bare, /Open orders.*BTCUSDT limit.*Sell.*0\.001 @ 76,000/s);
    canvasRun = { ...canvasRun, heldAlert: { word: "No stop", tone: "fail", body: "", gaps: [{ symbol: "BTCUSDT", side: "SHORT", position: "0.002", stops: "0" }] } };
    assert.match(render("LiveRunCanvas", {}), /SL <\/span><span class="text-fail-fg">No stop<\/span>/, "in the failure hue once the check found it");
    canvasRun = { ...canvasRun, heldAlert: undefined, running: false, ended: false, hostState: "unresolved" };
    assert.match(render("LiveRunCanvas", {}), /SL <\/span><span class="text-fg-faint">-<\/span>/, "a run no longer running shows no flag");
    canvasRun = { ...canvasRun, ended: true, hostState: "venue_flat" };
    assert.match(render("LiveRunCanvas", {}), /Positions.*None open/s, "an ended run is flat at Binance, whatever its records last say");
    canvasRun = { ...run, running: true, hostState: "running", orders: [], positions: [] };
    assert.match(render("LiveRunCanvas", {}), /Positions.*None open.*Open orders.*None/s);
  } finally { canvasView = undefined; canvasRun = undefined; draft = null; }
});
