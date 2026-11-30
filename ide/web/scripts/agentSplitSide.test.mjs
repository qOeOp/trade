import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { loader } from "./load.mjs";

// The History page's Validate… opens the Agent; in split mode the Agent lives in the right side's lower slot, so it
// must open there and leave Details above it (#4003). Shell.tsx shows a side's window only when that window's side
// (toolWindows) is the side it is open on.
const storage = new Map();
globalThis.window = { location: { search: "" }, localStorage: { getItem: (key) => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) } };
const empty = () => null;
const { namespace, loaded } = loader({ stubs: {
  react: { ...React, useState: (initial) => [initial, () => {}], useEffect() {} },
  "model/history": { pickedWay: () => ({ line: "line-1", version: "v1", validate: true }), validationAsk: () => "ask" },
  "state/agent": {
    agentPane: { get: () => "chat", set() {} }, chatControl: { get: () => null },
    useAgentService: () => "present",
  },
  "state/editors": { openSource() {}, locate() {} },
  "state/paper": { activeRun: () => null, startDialog: { set() {} }, starting: { get: () => new Set() }, usePaperRuns: () => [], usePaperService: () => "absent" },
  "state/atom": { atom: (v) => { let x = v; return { get: () => x, set: (y) => { x = y; } }; },
                  persistedAtom: (_k, v) => { let x = v; return { get: () => x, set: (y) => { x = y; } }; },
                  useAtom: (a) => a.get() },
  "state/selection": { useSelection: () => "v1", selection: { get: () => "v1" } },
  "state/stage": { chooseStage() {} },
  "state/shown": { useShown: () => ({ trial: null }) },
  "ui/Prose": { ProseBlocks: empty }, "ui/Section": { Section: empty },
  "ui/TextButton": { TextButton: function TextButton() { return null; } },
  "widgets/registry": { RENDERERS: new Proxy({}, { get: (_, title) => ({ title, Component: empty }) }) },
  "widgets/market/CoinsWindow": { CoinsWindow: empty },
  "widgets/market/NewsWindow": { NewsWindow: empty, NewsTools: empty },
  "widgets/paper/TradesWindow": { TradesWindow: empty, TradesTools: empty },
  "widgets/VersionTable": { VersionTableTools: empty },
  "shell/agent/AgentWindow": { AgentWindow: empty },
  "state/versionTree": { sourceTreeControl: {}, versionTreeControl: {} },
} });
const { PickedBar } = await namespace("widgets/history/LinePanels.tsx");
const { toolWindows } = await namespace("shell/toolWindows.ts");
const shell = loaded("state/shell.ts");

const descendants = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(descendants)
  : [node, ...descendants(node.props?.children)];
const validate = () => descendants(PickedBar({ lines: [], picked: { version: "v1", trial: null } }))
  .find((n) => n.type?.name === "TextButton" && n.props.children === "Validate…").props.onClick();
// What Shell.tsx draws: on each right slot, the window whose side is that slot and that is open there.
const drawn = () => {
  const { open, split } = shell.shell.get(), windows = toolWindows([{ type: "candidate-detail", items: [], default: null }], true, false, "research", split);
  return Object.fromEntries(["right", "split"].map((side) => [side, windows.find((w) => w.side === side && w.id === open[side])?.id ?? null]));
};

test("#4003: Validate… shows the Agent under Details in split mode, and alone at the right without it", () => {
  shell.resetShell();
  shell.toggleSplit();
  assert.deepEqual(drawn(), { right: "inspector", split: null });
  validate();
  assert.deepEqual(drawn(), { right: "inspector", split: "agent" });

  shell.resetShell();
  validate();
  assert.deepEqual(drawn(), { right: "agent", split: null });
});
