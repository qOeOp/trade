// ⌘K's "Switch theme (now: …)" names the current choice. Shell memoizes the commands, so the list must be
// rebuilt when the theme changes, or reopening the palette still shows the previous choice (#4700).
import assert from "node:assert/strict";
import { test } from "node:test";
import { find, hooks } from "./harness.mjs";
import { loader } from "./load.mjs";

// One Shell instance: a memo keeps its value until one of its dependencies changes.
const { react, render } = hooks();
const box = (v) => { let x = v; return { get: () => x, set: (y) => { x = y; }, subscribe: () => () => {} }; };
const theme = box("system"), island = box("editor");
const shellState = { open: { left: null, right: null, bottom: null }, size: {}, page: "lineage" };
let launching = false;
const shown = { stage: null }, hidden = [];
const Stripe = () => null, empty = () => null, CommandPalette = () => null, view = { widgets: [] };
const { Shell } = await loader({ stubs: {
  react,
  "react-resizable-panels": { Group: empty, Panel: empty, Separator: empty, usePanelRef: () => ({ current: null }) },
  "model/view": { useView: () => view, useWidget: () => undefined },
  "lib/keys": { bind: () => () => {} },
  "state/market": { useOverviewService: () => "absent" },
  "state/paper": { usePaperPanel: () => false },
  "widgets/paper/PaperDialogs": { PaperDialogs: empty }, "widgets/machines/MachinesDialog": { MachinesDialog: empty },
  "state/shell": { SIDES: ["left", "right", "bottom"], setSideSize() {}, useShell: () => shellState, shell: box(shellState),
                   activeIsland: island, paletteOpen: box(false), hideSide: (side) => hidden.push(side), showHistoryPage() {}, showLivePage() {},
                   showMarketPage() {}, showRunsPage() {}, toggleSide() {}, toggleToolWindow() {} },
  "state/theme": { theme, THEME_LABEL: { system: "System", light: "Light", dark: "Dark" }, cycleTheme() {}, useTheme: () => theme.get() },
  "state/linking": { requestFocus() {} },
  "state/editors": { showLineage() {} },
  "lib/plane": { executionPlane: () => false },
  "state/shown": { useShown: () => shown }, "state/liveRun": { useLaunching: () => launching },
  "state/liveWorkspace": { openLiveCredentials() {}, openLiveLaunch() {} },
  "shell/CommandPalette": { CommandPalette },
  "shell/Dimming": { Dimming: empty }, "shell/Editor": { Editor: empty }, "shell/RunDriver": { RunDriver: empty },
  "shell/MainToolbar": { MainToolbar: empty }, "shell/StatusBar": { StatusBar: empty }, "shell/Stripe": { Stripe },
  "shell/ToolWindowIsland": { ToolWindowIsland: empty },
  "shell/toolWindows": { toolWindows: () => [{ id: "trades", side: "bottom", renderer: { title: "Trades" } }] },
} }).namespace("shell/Shell.tsx");

const themeLabel = () => find(render(Shell, {}), CommandPalette).props.actions.find((a) => a.id === "theme").label;

test("the palette's theme command names the choice made after the commands were first built", () => {
  assert.equal(themeLabel(), "Switch theme (now: System)");
  theme.set("light");
  assert.equal(themeLabel(), "Switch theme (now: Light)");
});

test("Live's launch page takes the height of Trades, which has no run to list, and its toggles go with it (#7132)", () => {
  const offered = () => { const tree = render(Shell, {}); return [find(tree, Stripe).props.windows.map((w) => w.id), find(tree, CommandPalette).props.actions.some((a) => a.id === "side:bottom")]; };
  shellState.page = "runs"; launching = true; shown.stage = "live";
  assert.deepEqual(offered(), [[], false]);
  shown.stage = "backtest";
  assert.deepEqual(offered(), [["trades"], true]);
  shown.stage = "live"; launching = false;
  assert.deepEqual(offered(), [["trades"], true], "a run shown: its trades are listed again");
  // ⇧Esc hides the window in sight only: Trades, held back, is still open when it returns.
  const escape = () => find(render(Shell, {}), CommandPalette).props.actions.find((a) => a.id === "hide-active").run();
  shellState.open.bottom = "trades"; island.set("bottom"); launching = true; escape();
  assert.deepEqual(hidden, []);
  launching = false; escape();
  assert.deepEqual(hidden, ["bottom"]);
});
