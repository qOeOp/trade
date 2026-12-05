// First start's "Add this key" page: Copy goes through the clipboard helper, which falls back where the page is
// off a secure origin (a LAN http:// address), so the button neither throws nor says Copied for a refused copy.
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { namespace } from "./load.mjs";

globalThis.window ??= { setTimeout: () => 0 };  // Copied stays for the test; its reset is a timer

async function copyKey(copyText) {
  const slots = [];
  let cursor = 0;
  const hooks = { ...React,
    useState(initial) { const at = cursor++; if (!(at in slots)) slots[at] = initial; return [slots[at], (value) => { slots[at] = value; }]; },
    useRef(initial) { const at = cursor++; if (!(at in slots)) slots[at] = { current: initial }; return slots[at]; },
    useEffect() {},
  };
  const { FirstRun } = await namespace("widgets/FirstRun.tsx", { stubs: { react: hooks, "lib/clipboard": { copyText },
    "ui/Typing": { Typing: () => null }, "ui/External": { External: () => null }, "ui/Pressable": { Pressable: () => null },
    "ui/chat/Field": { FormButton: function FormButton() { return null; }, TextField: () => null },
    "state/atom": { useAtom: () => null }, "state/paper": { paperService: {} }, "lib/transport": { signedOut: () => false, pageFetch() {} } } });
  const setup = { state: "waiting", repository: "owner/ledger", public_key: "ssh-ed25519 AAAA key", step: null, refusal: null };
  const walk = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(walk) : [node, ...walk(node.props?.children)];
  const render = () => {
    cursor = 0;
    const page = FirstRun({ setup, onReady() {}, onOpen() {} });
    const key = walk(page).find((node) => node.type?.name === "CopyKey");
    cursor = 100;  // CopyKey's own state, apart from FirstRun's
    return walk(key.type(key.props)).find((node) => node.type?.name === "FormButton");
  };
  return render;
}

test("Copy hands the key to the clipboard helper and says Copied once it is copied", async () => {
  const copied = [];
  const button = await copyKey(async (text) => { copied.push(text); return true; });
  button().props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(copied, ["ssh-ed25519 AAAA key"]);
  assert.equal(button().props.children, "Copied");
});

test("a copy the browser refuses leaves the button saying Copy", async () => {
  const button = await copyKey(async () => false);
  button().props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(button().props.children, "Copy");
});
