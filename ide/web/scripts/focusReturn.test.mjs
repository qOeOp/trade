// Closing the palette or hiding a tool window from its header leaves keyboard focus on a control, not on <body>,
// where the next Tab would start again at the top of the page (#4116).
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { loader } from "./load.mjs";

class HTMLElement { constructor(name) { this.name = name; this.isConnected = true; } focus() { document.activeElement = this; } }
const body = new HTMLElement("body"), timers = [];
const document = { body, activeElement: body, querySelector: () => null };
const storage = new Map();
Object.assign(globalThis, { HTMLElement, document, CSS: { escape: (s) => s },
  window: { setTimeout: (f) => timers.push(f), location: { search: "" },
            localStorage: { getItem: (key) => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) } } });
const flush = () => timers.splice(0).forEach((f) => f());
const empty = () => null;
const { namespace } = loader({ stubs: {
  react: React,
  "state/agent": { agentPane: { get: () => "chat", set() {} }, chatControl: { get: () => null } },
  "state/editors": { locate() {} },
  "widgets/registry": { RENDERERS: new Proxy({}, { get: (_, title) => ({ title, Component: empty }) }) },
  "widgets/market/CoinsWindow": { CoinsWindow: empty },
  "widgets/market/NewsWindow": { NewsWindow: empty, NewsTools: empty },
  "widgets/paper/TradesWindow": { TradesWindow: empty, TradesTools: empty },
  "widgets/VersionTable": { VersionTableTools: empty },
  "shell/agent/AgentWindow": { AgentWindow: empty },
  "state/versionTree": { sourceTreeControl: {}, versionTreeControl: {} },
} });
const { atom } = await namespace("state/atom.ts");
const { returnFocus } = await namespace("shell/returnFocus.ts");
const { toolWindows } = await namespace("shell/toolWindows.ts");
const { shell, showToolWindow } = await namespace("state/shell.ts");

test("closing the palette gives focus back to the control that opened it", () => {
  const open = atom(false), opener = new HTMLElement("Version or command…");
  returnFocus(open);
  opener.focus();
  open.set(true);
  document.activeElement = new HTMLElement("palette input");
  open.set(false);
  document.activeElement = body;  // the dialog's content unmounted, with no trigger to focus
  flush();
  assert.equal(document.activeElement, opener);
});

test("a palette command that took focus keeps it", () => {
  const open = atom(false), opener = new HTMLElement("toolbar"), dialog = new HTMLElement("Run paper dialog");
  returnFocus(open);
  opener.focus();
  open.set(true);
  open.set(false);
  dialog.focus();
  flush();
  assert.equal(document.activeElement, dialog);
});

test("Hide in a tool window's header moves focus to that window's stripe button", () => {
  const stripe = new HTMLElement("Progress stripe button");
  document.querySelector = (selector) => selector === '[data-tool-window="progress"]' ? stripe : null;
  showToolWindow("progress", "bottom");
  const progress = toolWindows([{ type: "progress" }]).find((w) => w.id === "progress");
  new HTMLElement("Hide").focus();
  progress.actions().find((a) => a.id === "hide").run();
  assert.equal(shell.get().open.bottom, null);
  assert.equal(document.activeElement, stripe);
});
