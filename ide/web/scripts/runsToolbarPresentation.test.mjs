// Render the real main toolbar, Runs picker, stage actions and action group together, and the Runs page's stage
// tabs before its chart. Only unrelated widgets and command primitives are marked; no Paper or Live command is invoked.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { runServices } from "./harness.mjs";
import { loader } from "./load.mjs";

const paperRun = { paper_id: 777, candidate: "fixture-retest@1", state: "running", readings: { final_equity_usdt: "9876.54" } };
let shown, service, listing, stream, runsPage, liveRuns = [{ id: "fixture-live-run" }];
const opened = [];
const empty = () => null;
const button = ({ children }) => createElement("button", null, children);
const action = (name) => ({ run, candidate }) => createElement("button", { "data-action": name, "data-run": run?.paper_id, "data-candidate": candidate }, name);
const fixtures = {
  "model/view": { useWidget: () => null },
  "state/phone": { desktopLayout: { set: empty }, useNarrow: () => false },
  "state/shell": { paletteOpen: { set: empty }, useOnMarketPage: () => false, useOnRunsPage: () => runsPage },
  "ui/SearchTrigger": { SearchTrigger: empty },
  "icons/Icon": { Icon: () => createElement("svg") },
  "widgets/registry": { RENDERERS: { summary: { Component: empty } } },
  "shell/toolbar/LedgerWidget": { LedgerWidget: empty },
  "shell/toolbar/LineWidget": { LineWidget: empty },
  "shell/toolbar/VersionWidget": { VersionWidget: empty },
  "lib/plane": { executionPlane: () => false },
  "shell/toolbar/RecommendationWidget": { RecommendationWidget: empty },
  "shell/toolbar/SettingsMenu": { SettingsMenu: empty },
  "ui/hooks/useNow": { useNow: () => 0 },
  "ui/Dropdown": { PopoverWidget: ({ label, trigger }) => createElement("div", { "aria-label": label }, trigger) },
  "ui/TextButton": { TextButton: button },
  "widgets/runs/RunMenuList": { RunMenuList: empty },
  "state/liveWorkspace": { openLiveCredentials: () => opened.push("credentials") },
  "state/liveTrading": { useLiveTrading: () => ({ view: { runs: liveRuns } }) },
  "widgets/runs/RunTile": {
    DeleteButton: action("Delete paper"), RunButton: action("Stop paper"), StartButton: action("Run paper"),
    RunMenu: ({ children }) => createElement("div", { "data-paper-menu": "true" }, children),
    health: (run) => ({ tone: run.alarm ? "fail" : "meets", text: run.alarm ? "Needs attention" : "Paper running" }),
  },
  "ui/Tip": { Tip: ({ content, children }) => createElement("span", { title: content }, children) },
  "lib/transport": { serviceApi() {} },
  "state/paper": { usePaperRuns: () => ({ runs: listing }), usePaperService: () => service, ...runServices(() => service) },
  "state/paperStream": { useStream: () => stream },
  "state/shown": { useShown: () => shown },
  "widgets/paper/RunPicker": {
    alarming: (run) => run.alarm, runOrder: (runs) => runs,
    RunHealth: ({ run }) => createElement("span", { "data-paper-health": run.paper_id }, "Paper running"),
  },
};
const graph = loader({ stubs: fixtures,
  sources: ["shell/MainToolbar", "shell/toolbar/RunsWidget", "ui/ActionGroup", "lib/paperApi", "lib/place", "widgets/machines/MachineBadge"] });
const { MainToolbar } = await graph.namespace("shell/MainToolbar.tsx");
const render = (stage, { paper = true, paperService = "present", warning = false, retainedStream = true,
  onRuns = true, version = "selected-research@2", live = true } = {}) => {
  runsPage = onRuns;
  service = paperService;
  listing = [...(paper ? [paperRun] : []), ...(warning ? [{ ...paperRun, paper_id: 888, candidate: "other-paper@1", alarm: true }] : [])];
  stream = retainedStream ? { key: "777", readings: { final_equity_usdt: "8765.43" } } : null;
  shown = { stage, run: paper ? paperRun : null, chain: paper ? [paperRun] : [], version,
    trial: { trial_id: 321 }, liveRun: live ? { id: "fixture-live-run", candidate: "live-retest@3" } : null };
  return renderToStaticMarkup(createElement(MainToolbar));
};
const noPaperReadout = (html) => assert.doesNotMatch(html, /9876|8765|42%|Equity|Return|data-paper-health|Paper running|data-paper-menu|data-action="(?:Stop|Delete) paper"/);
const count = (html, pattern) => [...html.matchAll(pattern)].length;
const groups = (html) => count(html, /role="group" aria-label="Actions"/g);
const oneGroup = (html) => assert.equal(groups(html), 1);

test("Backtest toolbar names its selected version and trial without Paper readings, controls or running dot", () => {
  const html = render("backtest");
  assert.equal(groups(html), 0, "a remembered Paper run lends Backtest no action, and a live run starts from the Live tab");
  assert.match(html, /Backtest/);
  assert.match(html, /selected-research@2/);
  assert.match(html, /trial 321/);
  assert.doesNotMatch(html, /fixture-retest|<i\b|data-action="Run paper"/);
  noPaperReadout(html);
});

test("Backtest without Paper retains Run paper only under the original available-service condition", () => {
  for (const paperService of ["present", "offline", "absent", "unknown"]) {
    const html = render("backtest", { paper: false, paperService });
    assert.equal(groups(html), paperService === "present" ? 1 : 0);
    assert.match(html, /Backtest/);
    assert.match(html, /trial 321/);
    assert.doesNotMatch(html, /New live run/);
    if (paperService === "present") assert.match(html, /data-action="Run paper" data-candidate="selected-research@2"/);
    else assert.doesNotMatch(html, /data-action="Run paper"/);
    noPaperReadout(html);
  }
  assert.doesNotMatch(render("backtest", { paper: false, version: null }), /data-action="Run paper"/);
});

test("a global Paper warning is explicitly labelled when Backtest is selected", () => {
  const html = render("backtest", { warning: true });
  assert.match(html, /title="Paper · other-paper@1 · Needs attention"/);
  assert.match(html, /<span>Paper alert<\/span>/);
  assert.match(html, /Backtest/);
  noPaperReadout(html);
});

test("Paper toolbar keeps selected health and one set of lifecycle controls while equity belongs to the chart", () => {
  for (const retainedStream of [false, true]) {
    const html = render("paper", { retainedStream });
    oneGroup(html);
    assert.doesNotMatch(html, /9876|8765|42%|Equity|Return/);
    assert.match(html, /data-paper-health="777"/);
    assert.match(html, /data-paper-menu="true"/);
    assert.match(html, /data-action="Stop paper" data-run="777"/);
    assert.match(html, /data-action="Delete paper" data-run="777"/);
    assert.equal(count(html, /data-action="Stop paper"/g), 1);
    assert.equal(count(html, /data-action="Delete paper"/g), 1);
    assert.doesNotMatch(html, /<i\b/, "the run's health beside its name is its one status mark");
    assert.doesNotMatch(html, /Backtest|trial 321|data-action="Run paper"|New live run/);
  }
});

test("Live toolbar keeps its Settings action without borrowing retained Paper data", () => {
  for (const paper of [false, true]) for (const paperService of ["present", "offline"]) {
    const html = render("live", { paper, paperService });
    oneGroup(html);
    for (const text of ["Live", "live-retest@3", "Settings"]) assert.ok(html.includes(text));
    assert.doesNotMatch(html, /Requests/);
    assert.doesNotMatch(html, /New live run/);
    noPaperReadout(html);
    assert.doesNotMatch(html, /<i\b|Backtest|trial 321|data-action="Run paper"/);
  }
});

test("no stage puts New live run in the toolbar, with or without live runs", () => {
  for (const runs of [[], [{ id: "fixture-live-run" }]]) {
    liveRuns = runs;
    for (const stage of ["backtest", "paper", "live"]) assert.doesNotMatch(render(stage), /New live run/);
  }
  liveRuns = [{ id: "fixture-live-run" }];
});

test("non-Runs pages have no action group", () => {
  for (const stage of ["backtest", "paper", "live"]) assert.doesNotMatch(render(stage, { onRuns: false }), /role="group"|data-action/);
});

test("Live's toolbar action opens Settings and never dispatches a trading command", () => {
  render("live");
  opened.length = 0;
  const { useRunActions } = graph.loaded("shell/toolbar/RunsWidget.tsx");
  const { ActionButton } = graph.loaded("ui/ActionGroup.tsx");
  const click = (element) => {
    if (!element || typeof element !== "object") return;
    if (element.type === ActionButton) element.props.onClick();
    for (const child of [element.props?.children].flat()) click(child);
  };
  click(useRunActions());
  assert.deepEqual(opened, ["credentials"]);
});

test("the Runs page heads a selected version's unread or missing chart with its stage tabs, so Live is one click away", async () => {
  let page, backtest = { kind: "reading" }, items = [{ id: "v@1" }], service = "present", execution = false;
  const pageGraph = loader({ stubs: {
    "lib/plane": { executionPlane: () => execution },
    "model/view": { useWidget: (type) => (type === "candidate-detail" ? { items } : undefined) },
    "state/backtest": { backtestNote: () => "Reading the backtest", useBacktest: () => backtest },
    "lib/transport": { serviceApi() {} },
    "state/paper": { usePaperService: () => service, ...runServices(() => service) },
    "state/atom": { useAtom: () => null },
    "state/runData": { useRunData: () => null },
    "state/stage": { paperTab: {} },
    "state/shown": { useShown: () => page, useTargets: () => ({}) },
    "ui/Missing": { Skeleton: empty }, "widgets/charts/ChartSkeleton": { ChartSkeleton: ({ kind, note }) => createElement("p", { "data-kind": kind }, note) },
    "widgets/paper/ChartCard": { ChartCard: ({ run, paper }) => createElement("p", { "data-run": run?.paper_id, "data-paper": paper }, "chart") },
    "widgets/live/LiveRunCanvas": { LiveRunCanvas: empty },
    "widgets/runs/RunStages": { RunStages: ({ backtest: b, paper: p }) => createElement("nav", { "data-stages": `${b} ${p}` }) },
  }, sources: ["widgets/paper/RunsPage", "ui/Crashed", "ui/TextButton", "lib/paperApi", "lib/place"] });
  const { RunsPage } = await pageGraph.namespace("widgets/paper/RunsPage.tsx");
  const draw = (shown) => { page = { stage: "backtest", run: null, trial: null, ...shown }; return renderToStaticMarkup(createElement(RunsPage)); };
  assert.match(draw({ version: "v@1", trial: { trial_id: 3 } }), /data-stages="true false"[^]*data-kind="equity">Reading the backtest/, "while the backtest is read, its equity's outline");
  assert.match(draw({ version: "v@1" }), /data-stages="false false"[^]*Nothing to draw/, "with no chart to draw");
  assert.match(draw({ version: "v@1", run: paperRun, stage: "paper" }), /data-stages="false true"[^]*data-kind="candles">Reading the paper runs/, "a paper run opens on a contract");
  assert.doesNotMatch(draw({ version: null }), /data-stages/, "no version, no stages");
  assert.match(draw({ version: null }), /Pick a version in the lineage/);
  items = [];
  assert.match(draw({ version: null }), /No versions to show/, "no lineage to pick from on a view without versions");
  execution = true;
  assert.match(draw({ version: null }), /Pick a version or a run in the toolbar/, "#4913: an execution-plane Web picks in its toolbar");
  execution = false;
  // Paper not answering: a version's ledger backtest is still drawn, and its Paper stage says why it draws nothing.
  service = "offline";
  assert.match(draw({ version: "v@1", trial: { trial_id: 3 }, run: paperRun, stage: "paper" }), /data-stages="true true"[^]*Paper not answering[^]*The Paper daemon/);
  assert.match(draw({ version: "v@1", trial: { trial_id: 3 }, run: paperRun }), /data-stages="true true"[^]*Reading the backtest · Paper not answering/);
  backtest = { kind: "ready", body: { starting: 10000, cycles: [] } };
  assert.match(draw({ version: "v@1", trial: { trial_id: 3 }, run: paperRun }), /data-run="777" data-paper="Paper not answering">chart/);
  assert.match(draw({ version: null, run: paperRun, stage: "paper" }), /^<div[^]*Paper not answering[^]*The Paper daemon/);
});

test("the Trades window says why there is no paper run except beside the Runs page, which says it", async () => {
  let runsPage = true;
  const { TradesWindow } = await loader({ stubs: {
    "state/atom": { useAtom: () => "trades" },
    "state/backtest": { backtestNote: () => null, useBacktest: () => null },
    "state/paper": { usePaperService: () => "absent" },
    "state/paperStream": { tradesTab: {} },
    "state/compare": { useComparison: () => null },
    "state/runData": { useRunData: () => null },
    "state/shown": { useShown: () => ({ stage: null, trial: null }) },
    "state/shell": { useOnRunsPage: () => runsPage },
    "state/stage": { paperTab: {} },
    "widgets/paper/Cycles": { Cycles: empty },
    "widgets/paper/Events": { Events: empty, EventsTools: empty },
    "widgets/paper/Orders": { Orders: empty, useOrders: () => [] },
    "widgets/paper/Exceptions": { Exceptions: empty, exceptionsText: () => "", raised: () => [], scoped: () => [] },
    "widgets/paper/Compare": { Compare: empty, CompareTools: empty },
    "widgets/paper/Trades": { Trades: empty, useTradeRows: () => [] },
    "widgets/paper/Logs": { Logs: empty },
    "widgets/live/LiveTrades": { LiveTrades: empty, LiveTradesTools: empty },
  } }).namespace("widgets/paper/TradesWindow.tsx");
  const draw = () => renderToStaticMarkup(createElement(TradesWindow));
  assert.match(draw(), /No paper run/);
  assert.doesNotMatch(draw(), /not served/, "said once, by the Runs page");
  runsPage = false;
  assert.match(draw(), /Paper runs are not served by this IDE/, "the History page has no Runs page to say it");
});
