import assert from "node:assert/strict";
import { test } from "node:test";
import { storage } from "./harness.mjs";
import { loader } from "./load.mjs";

const kept = new Map();
globalThis.window = { location: { search: "" }, localStorage: storage(kept) };
const { namespace, loaded } = loader();
const state = await namespace("state/shell.ts");
const { bottomToolOnPage } = loaded("model/toolScope.ts");
const visible = () => ["progress", "readings", "table", "gaps", "trades", "coins", "news"]
  .filter((id) => bottomToolOnPage(id, state.shell.get().page));

test("20261106-07: bottom tools follow Market, Runs and research across repeated navigation", () => {
  state.resetShell();
  assert.deepEqual(visible(), ["progress", "readings", "table", "gaps"]);
  for (let visit = 0; visit < 2; visit++) {
    state.showMarketPage();
    assert.deepEqual(visible(), ["coins", "news"]);
    assert.equal(state.shell.get().open.bottom, "coins");
    state.showToolWindow("news", "bottom");
    state.showRunsPage();
    assert.deepEqual(visible(), ["trades"]);
    assert.equal(state.shell.get().open.bottom, "trades");
    state.toggleSide("bottom");
    state.toggleSide("bottom");
    assert.equal(state.shell.get().open.bottom, "trades", "the side shortcut reopens a tool on the current page");
    state.showResearchPage(false);
    assert.deepEqual(visible(), ["progress", "readings", "table", "gaps"]);
    assert.equal(state.shell.get().open.bottom, "progress");
    state.showResearchPage(true);
    assert.equal(state.shell.get().open.bottom, "progress");
  }
});

test("20261106-07: a hidden bottom side stays hidden on navigation and reopens with current context", () => {
  state.resetShell();
  state.showMarketPage();
  state.showToolWindow("news", "bottom");
  state.hideSide("bottom");
  state.showResearchPage(false);
  assert.equal(state.shell.get().open.bottom, null);
  state.toggleSide("bottom");
  assert.equal(state.shell.get().open.bottom, "progress");
});

test("the source is the research page's: another page leaves it, and a layout saved with it opens on it", async () => {
  const at = (s = state) => [s.shell.get().page, s.shell.get().source];
  state.resetShell();
  for (const [page, show] of [["runs", state.showRunsPage], ["market", state.showMarketPage], ["history", state.showHistoryPage]]) {
    state.showResearchPage(true);
    assert.deepEqual(at(), ["research", true]);
    show();
    assert.deepEqual(at(), [page, false]);
  }
  state.toggleToolWindow("inspector", "right");
  assert.equal(state.shell.get().page, "history", "a tool window leaves the page");
  state.showResearchPage(true);
  assert.deepEqual(at(await loader().namespace("state/shell.ts")), ["research", true]);
});

test("the former Live destination selects the Live stage inside Runs with shared Details and Trades", () => {
  state.resetShell();
  state.showRunsPage();
  state.showLivePage();
  assert.equal(state.shell.get().page, "runs");
  assert.deepEqual(visible(), ["trades"]);
  assert.equal(state.shell.get().open.bottom, "trades");
  assert.equal(state.shell.get().open.right, "inspector");
  const stages = loaded("state/stage.ts");
  assert.equal(stages.choiceOf(stages.choices.get(), null).stage, "live");
  state.toggleSide("bottom");
  state.toggleSide("bottom");
  assert.equal(state.shell.get().open.bottom, "trades");
  state.showMarketPage();
  state.toggleSide("bottom");
  assert.deepEqual(visible(), ["coins", "news"]);
  state.showRunsPage();
  assert.deepEqual(visible(), ["trades"]);
});

test("Details stays on Runs and Market without a research line, and only there", async () => {
  const empty = () => ({});
  const { namespace: windowsNamespace } = loader({ stubs: {
    "widgets/registry": { RENDERERS: new Proxy({}, { get: (_, title) => ({ title, Component: empty }) }) },
    "widgets/market/CoinsWindow": { CoinsWindow: empty },
    "widgets/market/NewsWindow": { NewsWindow: empty, NewsTools: empty },
    "widgets/paper/TradesWindow": { TradesWindow: empty, TradesTools: empty },
    "widgets/VersionTable": { VersionTableTools: empty },
  } });
  const { toolWindows } = await windowsNamespace("shell/toolWindows.ts");
  const details = (page) => toolWindows([], true, page).some((w) => w.id === "inspector");
  assert.equal(details("market"), true);
  assert.equal(details("runs"), true);
  assert.equal(details("research"), false, "research Details comes from the line's view");
});
