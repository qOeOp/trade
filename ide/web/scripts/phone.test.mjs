// The phone pages: its tabs, the sheet that starts a paper run, and a tab whose page crashed.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { NO_MACHINES } from "./harness.mjs";
import { loader } from "./load.mjs";

// The phone's tabs (state/phone.ts): which page each tab shows, and what another tab keeps.
{
  async function phone(address = "https://fixture.invalid/") {
    const listeners = new Map(), steps = [];
    const window = {
      location: new URL(address),
      matchMedia: () => ({ matches: true, addEventListener() {} }),
      sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
      addEventListener: (type, f) => listeners.set(type, f),
    };
    const history = {
      pushState: () => steps.push("push"),
      back: () => { steps.push("back"); listeners.get("popstate")(); },
      replaceState: (_s, _t, path) => { steps.push("replace"); window.location = new URL(path, window.location.href); },
    };
    const context = createContext({ URL, URLSearchParams, window, history });
    const graph = loader({ context, packages: [], stubs: { react: { useLayoutEffect() {}, useSyncExternalStore() {} } } });
    return { p: await graph.namespace("state/phone.ts"), steps, url: () => window.location };
  }

  test("tapping Runs again on a run's page goes back to the list, as the browser's back does", async () => {
    const { p, steps } = await phone();
    p.openRun({ kind: "paper", id: 7 });
    p.choosePhoneTab("runs");
    assert.equal(p.phoneTab.get(), "runs");
    assert.deepEqual(steps, ["push", "back"]);
    p.choosePhoneTab("runs");
    assert.deepEqual(steps, ["push", "back"], "on the list, Runs again does nothing");
  });

  test("a run opened from a link closes to the list and leaves the address", async () => {
    const { p, url } = await phone("https://fixture.invalid/?live=web-1");
    p.choosePhoneTab("runs");
    assert.equal(url().searchParams.has("live"), false);
  });

  test("another tab keeps the run's page for when Runs is tapped back", async () => {
    const { p, steps } = await phone();
    p.openRun({ kind: "live", id: "web-1" });
    p.choosePhoneTab("market");
    assert.equal(p.phoneTab.get(), "market");
    p.choosePhoneTab("runs");
    assert.equal(p.phoneTab.get(), "runs");
    assert.deepEqual(steps, ["push"], "switching back to Runs shows the run, not the list");
  });
}

// The phone's Run paper sheet says why it lists no version: still reading the lines, the read failed, or no open line
// has one; a running version is shown with that reason, not offered.
{
  async function sheet(index, runs = []) {
    const { RunPaperSheet } = await loader({ stubs: {
      "ui/Sheet": { Sheet: ({ children }) => children },
      "icons/marks": { RoleMark: () => null }, "icons/Icon": { Icon: () => null },
      "model/chain": { ACTIVE: new Set(["running"]) },
      "shell/phone/RunCards": { Version: ({ name }) => name },
      "state/researchLines": { useResearchLines: () => index },
      "state/researchReadings": { useLineReadings: () => ({ lines: { l1: { recommended: "a@1" } } }), followReadings: () => {} },
      "state/paper": { startDialog: { set() {} }, starting: new Map(), usePaperRuns: () => ({ runs, starting: [] }) },
      "state/atom": { useAtom: () => new Map() }, "state/machines": NO_MACHINES,
    } }).namespace("shell/phone/RunPaperSheet.tsx");
    return renderToStaticMarkup(createElement(RunPaperSheet, { open: true, onClose: () => {} }));
  }

  const line = { name: "l1", closed: false, candidates: ["a@1", "a@2"] };

  test("while the lines are read the sheet shows placeholder rows, not an empty list", async () => {
    const html = await sheet({ lines: [], loaded: false, error: null });
    assert.match(html, /class="skeleton /);
    assert.doesNotMatch(html, /No open research line/);
  });

  test("a failed read of the lines is said", async () => {
    assert.match(await sheet({ lines: [], loaded: false, error: "HTTP 502" }), /HTTP 502/);
  });

  test("the recommended version comes first and a running one is shown as running, not offered", async () => {
    const html = await sheet({ lines: [line], loaded: true, error: null }, [{ candidate: "a@2", state: "running" }]);
    assert.ok(html.indexOf("a@1") < html.indexOf("a@2"));
    assert.match(html, /disabled=""[^>]*>[^]*?a@2[^]*?Running/);
  });
}

// A phone tab whose render throws says so in the tab's place, under a tab bar that keeps working, instead of the
// page's crash screen taking the whole phone (#4695). The shell's tree is read directly: the boundary itself is
// panelCrash.test.mjs's.
{
  const Crashed = function Crashed() {}, RunsTab = () => null, MarketTab = () => null, ResearchTab = () => null;
  const shown = { tab: "runs", run: null }, plane = { execution: false };
  const { PhoneShell } = await loader({
    sources: ["shell/phone/PhoneShell"],
    packages: ["react/jsx-runtime"],
    stubs: {
      react: { useEffect() {} },
      "ui/Crashed": { Crashed },
      "ui/PhoneTabs": { PhoneTabs: () => null },
      "model/runSnapshot": { runsDot: () => undefined },
      "state/atom": { useAtom: (a) => a.get() },
      "state/liveTrading": { useLiveTrading: () => ({ view: { runs: [] } }) },
      "state/market": { useOverviewService: () => "present" },
      "state/paper": { usePaperRuns: () => null, usePaperService: () => "absent" },
      "widgets/machines/MachinesDialog": { MachinesDialog: () => null },
      "state/paperStream": { follow() {} },
      "state/researchReadings": { followReadings() {} },
      "state/phone": { choosePhoneTab() {}, phoneTab: { get: () => shown.tab }, usePhoneRoot() {}, usePhoneRun: () => shown.run },
      "widgets/paper/PaperDialogs": { PaperDialogs: () => null },
      "shell/phone/MarketTab": { MarketTab },
      "shell/phone/ResearchTab": { ResearchTab },
      "shell/phone/RunsTab": { RunsTab },
      "lib/plane": { executionPlane: () => plane.execution },
    },
  }).namespace("shell/phone/PhoneShell.tsx");

  /** What the shell's <main> holds for `tab`, with `run` open. */
  function drawn(tab, run = null) {
    Object.assign(shown, { tab, run });
    const main = [PhoneShell().props.children].flat().find((e) => e?.type === "main");
    return main.props.children;
  }

  test("each tab draws inside its own named boundary, so a throw leaves the tab bar", () => {
    for (const [tab, name, body] of [["runs", "Runs", RunsTab], ["market", "Market", MarketTab], ["research", "Research", ResearchTab]]) {
      const region = drawn(tab);
      assert.equal(region.type, Crashed, `${tab} has a boundary of its own`);
      assert.equal(region.props.name, name);
      assert.equal(region.props.children.type, body);
    }
  });

  test("the release host's execution-plane Web has no Research tab: a remembered one opens Runs", () => {
    plane.execution = true;
    try {
      assert.equal(drawn("research").props.children.type, RunsTab);
    } finally {
      plane.execution = false;
    }
  });

  test("another tab or another run draws again; the same one keeps its error", () => {
    const list = drawn("runs").props.reset;
    assert.deepEqual(drawn("runs").props.reset, list);
    assert.notDeepEqual(drawn("market").props.reset, list);
    const run = drawn("runs", { kind: "live", id: "web-1" }).props.reset;
    assert.notDeepEqual(run, list, "a run's page that threw draws again on the list");
    assert.deepEqual(drawn("runs", { kind: "live", id: "web-1" }).props.reset, run, "a new object for the same run is the same run");
  });
}
