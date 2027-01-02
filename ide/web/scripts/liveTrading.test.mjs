import assert from "node:assert/strict";
import { resolve } from "node:path";
import { test } from "node:test";
import { SourceTextModule } from "node:vm";
import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Tooltip } from "radix-ui";
import { loader, namespace, src, toned } from "./load.mjs";

let canvasRun, canvasView, canvasActions, draft = null, environment = "live", paperService = "absent", startBlocked = null;
const components = new SourceTextModule(`
  export { LiveCredentialsDialog } from "./widgets/live/LiveCredentialsDialog";
  export { LiveRunDetails } from "./widgets/live/LiveRunDetails";
  export { LiveFacts } from "./widgets/live/LiveFacts";
  export { LiveNoReply } from "./widgets/live/LiveNoReply";
  export { LiveRunIdentity } from "./widgets/live/LiveRunIdentity";
  export { LiveRunCanvas } from "./widgets/live/LiveRunCanvas";
  export { LivePaperAction } from "./widgets/live/LiveLaunch";
  export { CoinChip } from "./ui/CoinMenu";
`, { identifier: resolve(src, "live-component-test.ts") });
await components.link(loader({ stubs: {
  "state/shown": { useShown: () => ({ liveRun: canvasRun, version: null, trial: null }) },
  "state/liveTrading": { useLiveTrading: () => { const own = { machine: null, view: canvasView ?? blank, actions: canvasActions ?? {}, read: true }; return { ...own, places: [own] }; } },
  "widgets/live/LiveRunOn": { LiveRunOn: () => null },
  "state/liveWorkspace": { useLivePlace: () => ({ machine: null, view: canvasView ?? blank, actions: canvasActions ?? {}, read: true }), openLiveCredentials: () => {}, openLiveLaunch: () => {}, showLiveRun: () => {},
    FRESH_DRAFT: { version: null, edits: {}, preparedId: null },
    liveDraft: { get: () => draft, set: (next) => { draft = next; } }, useLiveDraft: () => draft,
    useLiveEnvironment: () => environment, liveEnvironment: { set: (next) => { environment = next; } } },
  "state/paper": { usePaperRuns: () => null, useListingAt: () => null, usePaperService: () => paperService, activeRun: () => undefined, startPaper: async () => false, useStarting: () => false,
    useStartBlocked: () => startBlocked },
  "state/shell": { showRunsPage: () => {} },
  "state/phone": { usePhone: () => false },
  "state/atom": { useAtom: () => ({}) },
  "state/timeZone": { useTimeZone: () => "UTC" },
  "state/stage": { choices: {}, choiceOf: () => ({}), chooseRun: () => {} },
  "model/view": { useView: () => ({ widgets: [] }), useWidget: () => undefined },
  "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
  "state/researchReadings": { useLineReadings: () => ({ lines: {} }) },
  "widgets/runs/RunStages": { RunStages: () => null },
  "widgets/live/LiveChart": { LiveChart: ({ run }) => createElement("div", null, `[chart of ${run.id}]`) },
  "widgets/live/LiveSwitches": { LiveSwitches: ({ view }) => createElement("span", null, `[switch ${view}]`),
    LiveEquity: ({ run }) => createElement("div", null, `[equity of ${run.id}]`) },
  "widgets/charts/ChartSwitches": { GROUP: "" },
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
const liveModel = await namespace("model/liveTrading.ts", { sources: ["lib/place"], packages: [] });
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
/** The Details panel of the view's first run. */
const details = (view, actions = {}) => {
  [canvasRun, canvasView, canvasActions] = [view.runs[0] ?? null, view, actions];
  try { return render("LiveRunDetails", {}); } finally { [canvasRun, canvasView, canvasActions] = [null, undefined, undefined]; }
};

test("a remote machine's key is removed on the machine: the settings name the command and offer no button", () => {
  const cred = { ref: "abcdef0123456789", savedAt: null, selected: true, available: true, runIds: [run.id] };
  const settings = (keysOnHost, runs = []) => render("LiveCredentialsDialog", { view: { ...blank, keysOnHost, runs, credentials: { live: [cred], demo: [] } }, actions: { removeCredential: async () => null }, close: noOp });
  assert.match(settings(false), /Remove local copy…/);
  assert.doesNotMatch(settings(true), /Remove local copy/);
  assert.match(settings(true), /live-key remove --environment live --ref abcdef0123456789/);
  assert.match(settings(true, [{ ...run, environment: "live", running: true }]), /Wait until this run ends.*live-key remove/, "the machine refuses it meanwhile");
});

test("unconnected dialog writes stay disabled and credential saving never implies account verification", () => {
  const credentials = render("LiveCredentialsDialog", { view: blank, actions: {}, close: noOp });
  assert.match(credentials, /No request will be sent/);
  assert.match(credentials, /does not connect to the exchange or check the account/);
  assert.equal((credentials.match(/type="password"/g) ?? []).length, 3);  // API key, API secret, Telegram bot token
  for (const control of credentials.matchAll(/<(?:input|button)\b[^>]*>/g)) {
    if (control[0].startsWith("<input") || control[0].includes('type="submit"')) assert.match(control[0], / disabled=""/);
  }
  const empty = render("LiveCredentialsDialog", { view: blank, actions: { saveCredentials: async () => null }, close: noOp });
  assert.match(empty, /<button[^>]* disabled=""[^>]*>Save credentials<\/button>/, "nothing typed, nothing to save");
  const html = details({ ...blank, runs: [run] });
  assert.match(html, /<button[^>]* disabled=""[^>]*>Check account<\/button>/);
  assert.doesNotMatch(html, /Start live/, "Details starts no run");
});

test("while a run of the environment still holds its keys, Save and Remove wait and say which run", () => {
  const credential = { ref: "cred-fixture", savedAt: "1794000000000000000", selected: true, removed: false, available: true, runIds: ["run-fixture"] };
  const view = (runs) => ({ ...blank, availability: "ready", credentials: { live: [credential], demo: [] }, runs });
  const actions = { saveCredentials: async () => null, removeCredential: async () => null };
  const busy = render("LiveCredentialsDialog", { view: view([{ ...run, environment: "live", running: true }]), actions, close: noOp });
  assert.match(busy, /<button[^>]* disabled=""[^>]*>Remove local copy…<\/button>/);
  assert.match(busy, /run-fixture is still running or unresolved and needs its key/);
  const demoRun = render("LiveCredentialsDialog", { view: view([{ ...run, environment: "demo", running: true }]), actions, close: noOp });
  assert.match(demoRun, /<button(?![^>]* disabled="")[^>]*>Remove local copy…<\/button>/, "a demo run never holds the live keys");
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

test("Details use the run-bound credential relation and exact decimal text", () => {
  const selected = { ref: "selected-but-unbound", savedAt: null, selected: true, available: true, runIds: [] };
  const bound = { ref: "original-bound-version", savedAt: "1000000000", selected: false, available: false, runIds: [run.id] };
  const html = details({ ...blank, runs: [run], credentials: { live: [selected, bound], demo: [] } });
  assert.match(html, /0\.001000000000000001/);
  assert.match(html, /Bound key<\/dt><dd[^>]*>original/);
  assert.match(html, /1970-01-01 00:00:01 UTC/);
  assert.match(html, /Key local copy<\/dt><dd[^>]*>Unavailable/);
  assert.doesNotMatch(html, /selected-but-unbound/);
  assert.match(details({ ...blank, runs: [run], credentials: { live: [selected], demo: [] } }), new RegExp(`Bound key</dt><dd[^>]*>${toned("-", "text-fg-ghost")}`));
  assert.match(render("LiveFacts", { title: "Native completion", facts: run.execution }), new RegExp(`Admission</dt><dd[^>]*>${toned("-", "text-fg-ghost")}`));
  assert.match(render("LiveFacts", { title: "Account observation", facts: [] }), /No observation received/);
});

test("a prepared run's Details show its account check and bound key, and start nothing", () => {
  const bound = { ref: "original-bound-version", savedAt: null, selected: false, available: true, runIds: [run.id] };
  const html = details({ ...blank, runs: [run], credentials: { live: [bound], demo: [] } }, { start: noOp });
  assert.match(html, /No account-check result/);
  assert.match(html, /Bound key<\/dt><dd[^>]*>original/);
  assert.doesNotMatch(html, /Start live|Confirm: real orders/);
  const unavailable = details({ ...blank, runs: [{ ...run, accountCheck: { state: "passed", readAt: null } }] });
  assert.match(unavailable, /Result<\/dt><dd[^>]*>.*Passed<\/dd>/);
  assert.match(unavailable, /Starting is currently unavailable/);
  const failed = details({ ...blank, runs: [{ ...run, accountCheck: { state: "failed", readAt: null, code: "LIVE_CLOCK" } }] });
  assert.match(failed, /Result<\/dt><dd[^>]*>.*Failed<\/dd>/);
  assert.doesNotMatch(failed, /LIVE_CLOCK/, "the refusal reads in words");
});

test("the current run exposes the full copyable identity without expanding details", () => {
  canvasRun = { ...run, id: "web-0123456789abcdef012", hostState: "running", host: [{ label: "Mode", value: "run" }] };
  for (const html of [render("LiveRunCanvas", {}), render("LiveRunIdentity", { run: canvasRun })]) {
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
  assert.match(page, new RegExp(`Status</dt><dd[^>]*><span[^>]*>${toned("Holding, no stop", "font-semibold", "text-fail-fg")}</span>`));
  // The long sentence is the info icon's, read whole by a screen reader and shown in its tooltip.
  assert.match(page, new RegExp(`Stop check</dt><dd[^>]*><span[^>]*>${toned("BTCUSDT LONG 0\\.002 · stops 0", "text-fail-fg")}<span role="img" tabindex="0" aria-label="What the check found: This run has a position with NO STOP at Binance[^"]*Close it or place a stop at Binance now\\."`));
  const note = { ...held, heldAlert: { ...held.heldAlert, word: "Holding, cancelling entries", tone: "misses", gaps: [], note: "cancelling 1 inherited entry order(s)" } };
  assert.match(render("LiveRunIdentity", { run: note, operation: true }), new RegExp(`Stop check</dt><dd[^>]*><span[^>]*>${toned("cancelling 1 inherited entry order\\(s\\)", "text-misses-fg")}`));
  // The contract's capsule says it too, in the failure hue, beside its side.
  const chip = render("CoinChip", { coin: { symbol: "BTCUSDT", side: "LONG", warn: "No stop" } });
  assert.match(chip, new RegExp(`>LONG</span>${toned("No stop", "text-fail-fg")}`));
  assert.doesNotMatch(render("CoinChip", { coin: { symbol: "BTCUSDT", side: "LONG" } }), /No stop/);
  assert.match(render("CoinChip", { coin: { symbol: "1000PEPEUSDT", side: null } }), /logos\/PEPE\.png".*>1000PEPEUSDT</);
  // Stops all in place: the amber paragraph and the plain host state it has had.
  canvasRun = { ...held, heldAlert: null, heldNotice: "This run holds only positions that have their stop at Binance" };
  assert.doesNotMatch(render("LiveRunCanvas", {}), /<p role="status" class="text-dense text-misses-fg"/, "the hold's explanation is an info icon, not a paragraph");
  assert.match(render("LiveRunIdentity", { run: canvasRun, operation: true }), /Status<\/dt><dd[^>]*><span[^>]*><span[^>]*>running<\/span><span role="img" tabindex="0" aria-label="This run holds an inherited position: This run holds only positions/);
  assert.doesNotMatch(render("LiveRunIdentity", { run: canvasRun, operation: true }), /Stop check/);
  assert.doesNotMatch(render("LiveRunIdentity", { run: { ...canvasRun, heldNotice: null }, operation: true }), /role="img"/, "a run that does not hold has no hold note");
});

test("executed and reconciled runs' Details show their observations and no account check", () => {
  for (const [mode, state] of [["run", "running"], ["run", "clean_stopped"], ["run", "unresolved"], ["reconcile", "running"], ["reconcile", "reconciled_flat"]]) {
    const ended = state.endsWith("_stopped") || state.endsWith("_flat");
    const observed = { ...run, ended, hostState: state, mode, host: [{ label: "Mode", value: mode }],
      account: [{ label: "USDT available", value: "73.4001" }], execution: [{ label: "Native terminal", value: null }] };
    const html = details({ ...blank, runs: [observed] }, { start: noOp, preflight: noOp, stop: noOp, refresh: noOp });
    assert.match(html, /73\.4001/);
    assert.equal(/Native completion/.test(html), ended);
    assert.match(html, /Stopping and custody/);
    assert.doesNotMatch(html, /New live run steps|Start live|>Check account<|No account-check result|then choose when to start/);
  }
});

test("Reconcile account… is offered only where Live would not refuse it", () => {
  const html = details({ ...blank, runs: [{ ...run, hostState: "unresolved", mode: "run", running: false, ended: false }] }, { reconcile: noOp });
  assert.doesNotMatch(html.match(/<button[^>]*>Reconcile account…<\/button>/)[0], / disabled=""/);
  assert.equal(liveModel.reconcileRefusal({ running: false, ended: false }), null);
  assert.match(liveModel.reconcileRefusal({ running: true, ended: false }), /still running/);
  assert.match(liveModel.reconcileRefusal({ running: false, ended: true }), /has ended/);
});

test("Run in Paper waits, saying why, while a start could only be refused", () => {
  const action = () => render("LivePaperAction", { candidate: "fixture-strategy@1", symbols: ["BTCUSDT"], unsealed: null,
    paper: { state: "unreconciled", paperId: null, reasons: [] } });
  paperService = "present";
  try {
    assert.doesNotMatch(action(), / disabled=""/);
    startBlocked = "No room for another paper run: 3 of 3 run";
    const blocked = action();
    assert.match(blocked, /<button[^>]* disabled=""[^>]*>Run in Paper on these contracts<\/button>/);
    assert.match(blocked, /No room for another paper run/);
  } finally { paperService = "absent"; startBlocked = null; }
});

test("prepared runs and all preflight phases keep Check account in Details, never a start", () => {
  for (const [mode, state] of [[null, "prepared"], ["preflight", "running"], ["preflight", "preflight_failed"], ["preflight", "preflight_complete"]]) {
    const prepared = { ...run, hostState: state, mode, host: [{ label: "Mode", value: mode }] };
    const html = details({ ...blank, runs: [prepared] }, { start: noOp, preflight: noOp });
    const button = html.match(/<button[^>]*>Check account<\/button>/)?.[0];
    assert.ok(button);
    assert.doesNotMatch(button, / disabled=""/);
    assert.doesNotMatch(html, /Start live/);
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
    assert.match(first, /Select a version: in the research graph/, "with no version selected there is no candidate");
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
    const over = render("LiveRunCanvas", {});
    assert.match(over, /aria-label="New live run"/, "the run it prepared, once shown, does not take the page away");
    assert.match(over, />Request stop…<\/button>/, "the run under the launch page can still be stopped");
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
    assert.doesNotMatch(html, /Confirm stop|aria-label="Stop /, "nothing is armed before the first click");
    canvasRun = { ...canvasRun, orders: [...canvasRun.orders, row("OrderAccepted", T, { client_order_id: "S-2", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "77000.0", quantity: "0.001" })] };
    assert.match(render("LiveRunCanvas", {}), / · SL <\/span>75,880 \/ 77,000.*Open orders.*None/s, "every working protective stop's trigger, not only the first");
    const entry = row("OrderAccepted", T, { client_order_id: "E-2", order_side: "SELL", order_type: "LIMIT", price: "76000.0", quantity: "0.001" });
    canvasRun = { ...canvasRun, orders: [entry] };
    const bare = render("LiveRunCanvas", {});
    assert.match(bare, new RegExp(`SL </span>${toned("No stop", "text-misses-fg")}`), "a running position without a stop is flagged before any check");
    assert.match(bare, /Open orders.*BTCUSDT limit.*Sell.*0\.001 @ 76,000/s);
    canvasRun = { ...canvasRun, heldAlert: { word: "No stop", tone: "fail", body: "", gaps: [{ symbol: "BTCUSDT", side: "SHORT", position: "0.002", stops: "0" }] } };
    assert.match(render("LiveRunCanvas", {}), new RegExp(`SL </span>${toned("No stop", "text-fail-fg")}`), "in the failure hue once the check found it");
    canvasRun = { ...canvasRun, heldAlert: undefined, running: false, ended: false, hostState: "unresolved" };
    assert.match(render("LiveRunCanvas", {}), new RegExp(`SL </span>${toned("-", "text-fg-faint")}`), "a run no longer running shows no flag");
    canvasRun = { ...canvasRun, ended: true, hostState: "venue_flat" };
    assert.match(render("LiveRunCanvas", {}), /Positions.*None open/s, "an ended run is flat at Binance, whatever its records last say");
    canvasRun = { ...run, running: true, hostState: "running", orders: [], positions: [] };
    assert.match(render("LiveRunCanvas", {}), /Positions.*None open.*Open orders.*None/s);
  } finally { canvasView = undefined; canvasRun = undefined; draft = null; }
});
