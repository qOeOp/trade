// Connecting DoltHub later is the user's own step on the IDE's page (docs/plans/product-distribution-20261208.zh.md
// §4.4, §4.5): before a key is made it says what connecting publishes and asks only for a key; with the key it asks for
// the repository and connects there, and cannot be closed while it connects; once published it asks nothing.
import assert from "node:assert/strict";
import { test } from "node:test";
import { drawn, hooks, text, walk } from "./harness.mjs";
import { namespace } from "./load.mjs";

globalThis.window ??= { setInterval: () => 0, clearInterval() {} };

const ledger = (over = {}) => ({ state: "done", local: true, repository: null, public_key: null,
  connect: { state: "idle", step: null, refusal: null }, refusal: null, ...over });

const buttons = (tree) => walk(tree).filter((node) => node.type?.name === "FormButton");

test("before a key it says what is published for good and asks only for a key", async () => {
  const { react, render } = hooks();
  const made = [];
  const { ConnectDoltHub } = await load(react, ledger(), made);
  render(ConnectDoltHub, { close() {} });
  const tree = drawn(render(ConnectDoltHub, { close() {} }));
  const said = walk(tree).find((node) => node.type?.name === "Consequences");
  assert.match(text(said.type({})), /public/);
  assert.match(text(said.type({})), /cannot be shown unedited/);
  const [close, make] = buttons(tree);
  assert.equal(text(close), "Close");
  assert.equal(text(make.props.children), "Make a DoltHub key");
  await make.props.onClick();
  assert.deepEqual(made, ["key"]);
});

const stubs = {
  "ui/Field": { FormButton: function FormButton() { return null; }, TextField: function TextField() { return null; } },
  "ui/primitives": { External: () => null, PANEL: "", SCRIM: "" }, "ui/Typing": { Typing: function Typing() { return null; } },
  "state/ledgerPages": { showLedger() {} }, "widgets/FirstRun": { CopyKey: function CopyKey() { return null; }, Failure: function Failure() { return null; } },
  "radix-ui": { Dialog: { Root: "root", Portal: "portal", Overlay: "overlay", Content: "content", Title: "title", Description: "description" } } };

async function load(react, answer, asked) {
  const stubbed = { ...react, useEffect() {}, useState(initial) {
    const pair = react.useState(initial);
    return initial === "reading" ? [answer, pair[1]] : pair;
  } };
  return namespace("widgets/ledger/ConnectDoltHub.tsx", { stubs: { ...stubs, react: stubbed,
    "lib/setupApi": { readLedger: async () => answer, makeKey: async () => { asked.push("key"); return answer; },
      connectDoltHub: async (repository) => { asked.push(repository); return answer; },
      namesRepository: (t) => t.includes("/"), stepLine: (s) => s } } });
}

test("with the key it connects the repository named", async () => {
  const { react, render } = hooks();
  const asked = [];
  const { ConnectDoltHub } = await load(react, ledger({ public_key: "public half" }), asked);
  let tree = drawn(render(ConnectDoltHub, { close() {} }));
  const field = walk(tree).find((node) => node.type?.name === "TextField");
  field.props.onValue("owner/research");
  tree = drawn(render(ConnectDoltHub, { close() {} }));
  const form = walk(tree).find((node) => node.type === "form");
  form.props.onSubmit({ preventDefault() {} });
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(asked, ["owner/research"]);
  assert.ok(walk(tree).some((node) => node.type?.name === "CopyKey"), "the key to add is shown");
});

test("a published ledger asks nothing", async () => {
  const { react, render } = hooks();
  const { ConnectDoltHub } = await load(react, ledger({ local: false, repository: "owner/research" }), []);
  const tree = drawn(render(ConnectDoltHub, { close() {} }));
  assert.equal(buttons(tree).length, 1, "only Close");
  assert.match(text(tree), /publishes every change/);
});

test("while it connects it cannot be closed, and only its reads of the progress reach the status bar", async () => {
  const { react, settle } = hooks({ effects: "deps" }), keyed = ledger({ public_key: "public half" });
  const connecting = { ...keyed, connect: { state: "running", step: "s", refusal: null } }, published = ledger({ local: false, repository: "o/r" });
  const reads = [keyed, null, published], bar = [], answers = [{ code: "BUSY", message: "a replay runs" }, connecting];
  let poll, closed = 0;
  globalThis.window = { setInterval: (f) => { poll = f; return 1; }, clearInterval: () => { poll = null; } };
  const { ConnectDoltHub } = await namespace("widgets/ledger/ConnectDoltHub.tsx", { stubs: { ...stubs, react,
    "state/ledgerPages": { showLedger: (l) => { bar.push(l); } },
    "lib/setupApi": { readLedger: async () => reads.shift(), makeKey() {}, connectDoltHub: async () => answers.shift(), namesRepository: () => true, stepLine: (s) => s } } });
  const draw = async () => { await new Promise(setImmediate); return drawn(settle(ConnectDoltHub, { close: () => { closed += 1; } })); };
  const close = (tree) => { tree.props.onOpenChange(false); return buttons(tree).find((node) => text(node) === "Close").props.disabled; };
  const refused = (tree) => walk(tree).find((node) => node.type?.name === "Failure")?.props.refusal.code;
  await draw();
  const send = async () => { walk(await draw()).find((node) => node.type === "form").props.onSubmit({ preventDefault() {} }); };
  await send();
  assert.equal(buttons(await draw()).at(-1).props.disabled, false, "asked again after a refusal");
  assert.equal(refused(await draw()), "BUSY");
  await send();
  const busy = await draw();
  assert.deepEqual([close(busy), closed, bar], [true, 0, []]);
  await draw(); poll();
  assert.equal(close(await draw()), true, "a read nothing answered changes nothing");
  poll();
  assert.deepEqual([close(await draw()), closed, bar], [false, 1, [published]]);
});
