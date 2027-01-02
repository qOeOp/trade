// A key save that had no reply and is then refused on Send again says so in Live settings: its card goes, so the
// dialog shows Live's refusal (LIVE_CREDENTIAL_BUSY while a run still needs the key), not nothing.
import assert from "node:assert/strict";
import { resolve } from "node:path";
import { test } from "node:test";
import { SourceTextModule } from "node:vm";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, src } from "./load.mjs";

// Hook state kept across two server renders, slot by call order, so a click's effect can be drawn.
const slots = []; let at = 0;
const useState = (initial) => { const i = at++; if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
  return [slots[i], (next) => { slots[i] = typeof next === "function" ? next(slots[i]) : next; }]; };
const useRef = (initial) => { const i = at++; if (!(i in slots)) slots[i] = { current: initial }; return slots[i]; };
const clicks = new Map(), fields = new Map();
const TextField = ({ label, onValue }) => { fields.set(label, onValue); return null; };
const FormButton = ({ children, onClick, disabled }) => { if (onClick) clicks.set([children].flat().join(""), onClick);
  return React.createElement("button", { disabled, type: "button" }, children); };

async function dialog(view, actions) {
  slots.length = 0;
  const mod = new SourceTextModule(`export { LiveCredentialsDialog } from "./widgets/live/LiveCredentialsDialog";`,
    { identifier: resolve(src, "live-credentials-resend-test.ts") });
  await mod.link(loader({ stubs: {
    react: { ...React, default: React, useState, useRef }, "ui/Field": { FormButton, TextField },
    "state/liveWorkspace": { useLiveEnvironment: () => "live", liveEnvironment: { set() {} } },
    "widgets/live/LiveRunOn": { LiveRunOn: () => null },
    "state/timeZone": { useTimeZone: () => "UTC" }, "icons/Icon": { Icon: () => null },
    "widgets/live/LiveDialogFrame": { LiveDialogFrame: ({ notice, children, footer }) => React.createElement("div", null, notice, children, footer) },
  } }).link);
  await mod.evaluate();
  let tree;
  const Seen = (props) => tree = mod.namespace.LiveCredentialsDialog(props);
  return { draw: () => { at = 0; return renderToStaticMarkup(React.createElement(Seen, { view, actions, close() {} })); }, tree: () => tree };
}
const blank = { availability: "ready", notice: null, runs: [], planFields: [], requests: [], credentials: { live: [], demo: [] },
  notify: { configured: false, lastSentNs: null, lastError: null, dropped: 0 } };
const walk = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(walk) : [node, ...walk(node.props?.children)];

test("a key and secret copied with spaces or line breaks around them are saved without them; blanks are not saved", async () => {
  const sent = [], { draw, tree } = await dialog(blank, { saveCredentials: async (input) => { sent.push([input.api_key, input.api_secret]); return { outcome: "effect_recorded" }; } });
  const off = (html) => /<button([^>]*)>Save credentials/.exec(html)[1].includes("disabled");
  draw(); fields.get("API key")(" k1\n"); fields.get("API secret")(" \n");
  assert.equal(off(draw()), true);
  fields.get("API secret")("\ts1 ");
  assert.equal(off(draw()), false);
  walk(tree()).find((node) => node.type === "form").props.onSubmit({ preventDefault() {} });
  await new Promise((done) => setImmediate(done));
  assert.deepEqual(sent, [["k1", "s1"]]);
});

test("a key save refused after Send again shows Live's refusal", async () => {
  const request = { request_id: "web-fake", action: "credential_save", target: {}, outcome: "no_reply" };
  const refused = { ...request, outcome: "refused", code: "LIVE_CREDENTIAL_BUSY", message: "a run still needs its key" };
  const { draw } = await dialog({ ...blank, requests: [request],
    credentials: { live: [{ ref: "cred-fake", savedAt: "1", selected: true, removed: false, available: true, runIds: [] }], demo: [] } },
    { saveCredentials: async () => ({}), removeCredential: async () => ({}), resend: async () => refused });
  assert.doesNotMatch(draw(), /LIVE_CREDENTIAL_BUSY/);
  await clicks.get("Send again")();
  assert.match(draw(), /Not saved: LIVE_CREDENTIAL_BUSY · a run still needs its key/);
});
