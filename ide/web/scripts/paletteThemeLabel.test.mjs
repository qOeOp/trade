// ⌘K's "Switch theme (now: …)" names the current choice. Shell memoizes the commands, so the list must be
// rebuilt when the theme changes, or reopening the palette still shows the previous choice (#4700).
import assert from "node:assert/strict";
import { test } from "node:test";
import { find, hooks } from "./harness.mjs";
import { loader } from "./load.mjs";

// One Shell instance: a memo keeps its value until one of its dependencies changes.
const { react, render } = hooks();
const box = (v) => { let x = v; return { get: () => x, set: (y) => { x = y; }, subscribe: () => () => {} }; };
const theme = box("system");
const shellState = { open: { left: null, right: null, split: null, bottom: null }, size: {}, page: "lineage", split: false };
const empty = () => null, CommandPalette = () => null, view = { widgets: [] };
const { Shell } = await loader({ stubs: {
  react,
  "react-resizable-panels": { Group: empty, Panel: empty, Separator: empty, usePanelRef: () => ({ current: null }) },
  "model/view": { useView: () => view, useWidget: () => undefined },
  "lib/keys": { bind: () => () => {} },
  "state/agent": { useAgentService: () => "absent" },
  "state/market": { useOverviewService: () => "absent" },
  "state/paper": { usePaperPanel: () => false },
  "widgets/paper/PaperDialogs": { PaperDialogs: empty },
  "state/shell": { SIDES: ["left", "right", "split", "bottom"], setSideSize() {}, useShell: () => shellState, shell: box(shellState),
                   activeIsland: box("editor"), paletteOpen: box(false), hideSide() {}, showHistoryPage() {}, showLivePage() {},
                   showMarketPage() {}, showRunsPage() {}, toggleSide() {}, toggleSplit() {}, toggleToolWindow() {} },
  "state/theme": { theme, THEME_LABEL: { system: "System", light: "Light", dark: "Dark" }, cycleTheme() {}, useTheme: () => theme.get() },
  "state/linking": { requestFocus() {} },
  "state/editors": { showLineage() {} },
  "lib/plane": { executionPlane: () => false },
  "state/liveWorkspace": { openLiveCredentials() {}, openLiveLaunch() {} },
  "shell/agent/AgentRuntime": { AgentRuntime: empty },
  "shell/CommandPalette": { CommandPalette },
  "shell/Dimming": { Dimming: empty }, "shell/Editor": { Editor: empty }, "shell/RunDriver": { RunDriver: empty },
  "shell/MainToolbar": { MainToolbar: empty }, "shell/StatusBar": { StatusBar: empty }, "shell/Stripe": { Stripe: empty },
  "shell/ToolWindowIsland": { ToolWindowIsland: empty },
  "shell/toolWindows": { toolWindows: () => [] },
} }).namespace("shell/Shell.tsx");

const themeLabel = () => find(render(Shell), CommandPalette).props.actions.find((a) => a.id === "theme").label;

test("the palette's theme command names the choice made after the commands were first built", () => {
  assert.equal(themeLabel(), "Switch theme (now: System)");
  theme.set("light");
  assert.equal(themeLabel(), "Switch theme (now: Light)");
});
