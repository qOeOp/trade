// Closing the palette or hiding a tool window that holds focus leaves keyboard focus on a control, not on <body>,
// where the next Tab would start again at the top of the page (#4116).
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { loader } from "./load.mjs";

class HTMLElement {
  constructor(name, parent = null) { this.name = name; this.parent = parent; this.isConnected = true; }
  focus() { document.activeElement = this; }
  contains(other) { for (let at = other; at; at = at.parent) if (at === this) return true; return false; }
}
const body = new HTMLElement("body"), timers = [];
const document = { body, activeElement: body, querySelector: () => null };
Object.assign(globalThis, { HTMLElement, document, CSS: { escape: (s) => s }, window: { setTimeout: (f) => timers.push(f) } });
const flush = () => timers.splice(0).forEach((f) => f());
// Hooks run as the test says: effects at once, a layout effect's cleanup when the test unmounts.
let cleanups = [], refs = [];
const react = { ...React, useEffect: (f) => { f(); }, useLayoutEffect: (f) => { cleanups.push(f()); },
  useRef: (v) => { const r = { current: v }; refs.push(r); return r; }, useState: (v) => [v, () => {}], useMemo: (f) => f() };
const empty = () => null, atomOf = (v) => { const ls = new Set(); return { get: () => v, set: (n) => { v = n; ls.forEach((l) => l()); }, subscribe: (l) => (ls.add(l), () => ls.delete(l)) }; };
const paletteOpen = atomOf(false);
const { namespace } = loader({ stubs: {
  react, cmdk: { Command: new Proxy(empty, { get: () => empty }) },
  "state/atom": { atom: atomOf, useAtom: (a) => a.get() },
  "state/shell": { paletteOpen, showRunsPage() {}, activeIsland: atomOf("editor") },
  "state/navigate": { showVersion() {}, showCoin() {} }, "state/market": { useSnapshot: () => null }, "state/selection": { useSelection: () => null, select() {} },
  "state/researchLines": { useResearchLines: () => ({ lines: [] }) }, "state/researchReadings": { useLineReadings: () => ({ lines: {} }) },
  "state/paper": { isStopping: () => false, startDialog: {}, starting: atomOf(new Map()), stopDialog: {}, stopping: atomOf(new Set()),
    usePaperRuns: () => null, usePaperService: () => "absent" },
  "icons/Icon": { Icon: empty }, "widgets/VersionLine": { VersionLine: empty, VersionName: empty }, "ui/PanelHeader": { PanelHeader: empty }, "ui/ScrollArea": { ScrollArea: empty },
} });
const { CommandPalette } = await namespace("shell/CommandPalette.tsx");
const { ToolWindowIsland } = await namespace("shell/ToolWindowIsland.tsx");

test("closing the palette gives focus back to the control that opened it", () => {
  CommandPalette({ actions: [] });
  const opener = new HTMLElement("Version or command…");
  opener.focus();
  paletteOpen.set(true);
  document.activeElement = new HTMLElement("palette input");
  paletteOpen.set(false);
  document.activeElement = body;  // the dialog's content unmounted, with no trigger to focus
  flush();
  assert.equal(document.activeElement, opener);
});

test("a palette command that took focus keeps it", () => {
  const opener = new HTMLElement("toolbar"), dialog = new HTMLElement("Run paper dialog");
  opener.focus();
  paletteOpen.set(true);
  paletteOpen.set(false);
  dialog.focus();
  flush();
  assert.equal(document.activeElement, dialog);
});

const progress = { id: "progress", side: "bottom", renderer: { title: "Progress", Component: empty }, actions: () => [], widget: { type: "progress" } };
function hideWith(focused) {
  cleanups = []; refs = [];
  const island = new HTMLElement("island"), stripe = new HTMLElement("Progress stripe button");
  document.querySelector = (selector) => selector === '[data-tool-window="progress"]' ? stripe : null;
  ToolWindowIsland({ side: "bottom", open: progress });
  if (refs[0]) refs[0].current = island;
  (focused === "inside" ? new HTMLElement("Hide", island) : focused).focus();
  cleanups.forEach((f) => f?.());  // hidden by Hide, ⇧Esc, its shortcut or ⌘J alike: the island unmounts
  return stripe;
}

test("hiding a tool window that holds focus moves it to that window's stripe button", () => {
  const stripe = hideWith("inside");
  assert.equal(document.activeElement, stripe);
});

test("hiding a tool window leaves focus elsewhere where it is", () => {
  const editor = new HTMLElement("editor");
  hideWith(editor);
  assert.equal(document.activeElement, editor);
});
