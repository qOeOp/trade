import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

// A phone tab whose render throws says so in the tab's place, under a tab bar that keeps working, instead of the
// page's crash screen taking the whole phone (#4695). The shell's tree is read directly: the boundary itself is
// panelCrash.test.mjs's.
const Crashed = function Crashed() {}, RunsTab = () => null, MarketTab = () => null, ResearchTab = () => null;
const shown = { tab: "runs", run: null };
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
    "state/market": { pricesWanted: { set() {} }, useOverviewService: () => "present" },
    "state/paper": { usePaperRuns: () => null, usePaperService: () => "absent" },
    "state/paperStream": { follow() {} },
    "state/researchReadings": { followReadings() {} },
    "state/phone": { choosePhoneTab() {}, phoneTab: { get: () => shown.tab }, usePhoneRoot() {}, usePhoneRun: () => shown.run },
    "widgets/paper/PaperDialogs": { PaperDialogs: () => null },
    "shell/phone/MarketTab": { MarketTab },
    "shell/phone/ResearchTab": { ResearchTab },
    "shell/phone/RunsTab": { RunsTab },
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

test("another tab or another run draws again; the same one keeps its error", () => {
  const list = drawn("runs").props.reset;
  assert.deepEqual(drawn("runs").props.reset, list);
  assert.notDeepEqual(drawn("market").props.reset, list);
  const run = drawn("runs", { kind: "live", id: "web-1" }).props.reset;
  assert.notDeepEqual(run, list, "a run's page that threw draws again on the list");
  assert.deepEqual(drawn("runs", { kind: "live", id: "web-1" }).props.reset, run, "a new object for the same run is the same run");
});
