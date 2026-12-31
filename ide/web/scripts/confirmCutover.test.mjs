// The move to a later version line is the user's to confirm on the IDE's page (docs/plans/product-distribution-
// 20261208.zh.md §4.4, §4.7): it names the line the version starts, says what the move ends (the ledger in use, kept
// as an archive for good when it is not published; Paper's runs) and only then writes the confirmation.
import assert from "node:assert/strict";
import { test } from "node:test";
import { drawn, hooks, text, walk } from "./harness.mjs";
import { namespace } from "./load.mjs";

const stubs = (asked = []) => ({
  "lib/setupApi": { readLedger: async () => null, confirmCutover: async (v) => { asked.push(v); return { code: "X", message: "" }; }, withdrawCutover: async () => null },
  "state/ledgerPages": { showLedger() {} }, "state/paper": { useListingAt: () => null }, "state/researchLines": { useResearchLines: () => ({ lines: [], loaded: false, error: null }) },
  "ui/Field": { FormButton: function FormButton() { return null; } }, "ui/primitives": { PANEL: "", SCRIM: "" },
  "widgets/FirstRun": { Failure: () => null }, "radix-ui": { Dialog: {} } });
const ledger = (over = {}) => ({ state: "done", local: true, repository: null, line: "v0.9", cutover: null, ...over });

test("a version's line is the one deploy/generation.py names", async () => {
  const { lineOf } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: stubs() });
  assert.equal(lineOf("0.10.0"), "v0.10");
  assert.equal(lineOf("1.2.3"), "v1");
  assert.equal(lineOf("0.10"), null);
});

test("what the move ends: an unpublished ledger kept for good, a published one's main replaced, the open research lines and the Paper runs", async () => {
  const { Ends } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: stubs() });
  const kept = text(Ends({ ledger: ledger(), open: [], running: [] }));
  assert.match(kept, /ledger of line v0\.9 stops taking research/);
  assert.match(kept, /archive on this computer, with every earlier line's, for good/);
  assert.match(kept, /No research line is open.*No Paper run is running/);
  const published = text(Ends({ ledger: ledger({ local: false, repository: "owner/research" }), open: ["cs-a", "cs-b"], running: ["cs-a", "#7"] }));
  assert.match(published, /branch v0\.9 of owner\/research, whose main the new line's ledger replaces/);
  assert.match(published, /2 research lines are open and can be neither continued nor closed after the move: cs-a, cs-b\./);
  assert.match(published, /2 Paper runs are stopped and sealed: cs-a, #7/);
  const unread = text(Ends({ ledger: ledger(), open: null, running: null }));
  assert.match(unread, /neither continued nor closed after the move \(the lines cannot be read just now\)/);
  assert.match(text(Ends({ ledger: ledger(), open: "reading", running: [] })), /after the move \(the lines are being read\)/);
  assert.match(unread, /Paper's runs cannot be read just now/);
});

test("a ledger that cannot be read offers no move and claims nothing about it", async () => {
  const runner = hooks({ effects: "every" }), asked = [];
  const refused = ledger({ local: false, repository: null, refusal: { code: "LEDGER_UNAVAILABLE", message: "restarting" } });
  const { ConfirmCutover } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: { ...stubs(asked),
    react: runner.react, "lib/setupApi": { readLedger: async () => refused, confirmCutover: async () => null, withdrawCutover: async () => null } } });
  const props = { version: "0.10.0", close() {} };
  runner.render(ConfirmCutover, props);
  await new Promise((resolve) => setTimeout(resolve, 0));
  const tree = drawn(runner.settle(ConfirmCutover, props));
  assert.match(text(tree), /cannot be read just now/);
  assert.doesNotMatch(text(tree), /forced push|Move to version/);
  assert.equal(walk(tree).filter((node) => node.type?.name === "FormButton").length, 1, "only Close");
});

test("a confirmation is sent once, its refusal shown until one is taken, and then shown here and in the status bar", async () => {
  const runner = hooks({ effects: "deps" }), sent = [], bar = [];
  let loading = true;
  const confirmed = ledger({ cutover: { version: "0.10.0", line: "v0.10" } }), answers = [{ code: "SETUP_UNAVAILABLE", message: "down" }, confirmed];
  const { ConfirmCutover } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: { ...stubs(), react: runner.react,
    "state/researchLines": { useResearchLines: () => ({ lines: [{ name: "cs-ended", closed: true }, { name: "cs-open", closed: false }], loaded: true, loading, error: null }) },
    "state/ledgerPages": { showLedger: (l) => { bar.push(l); } }, "widgets/FirstRun": { Failure: function Failure() { return null; } },
    "lib/setupApi": { readLedger: async () => ledger(), confirmCutover: (version) => { sent.push(version); return new Promise((done) => setImmediate(() => done(answers.shift()))); }, withdrawCutover: async () => { sent.push("back"); return ledger(); } } } });
  const draw = () => drawn(runner.settle(ConfirmCutover, { version: "0.10.0", close() {} })), later = () => new Promise((done) => setTimeout(done, 5));
  const button = (tree) => walk(tree).find((node) => node.type?.name === "FormButton"), refused = (tree) => walk(tree).some((node) => node.type?.name === "Failure");
  draw(); await later();
  const open = () => walk(draw()).find((node) => node.type?.name === "Ends").props.open;
  assert.equal(open(), "reading", "an older list is not stated as current");
  loading = false;
  assert.deepEqual(open(), ["cs-open"], "the closed line is not named");
  button(draw()).props.onClick();
  assert.equal(button(draw()).props.disabled, true, "not sent twice");
  await later();
  assert.deepEqual([refused(draw()), button(draw()).props.disabled, bar], [true, false, []]);
  button(draw()).props.onClick(); await later();
  assert.match(text(draw()), /You confirmed the move to version 0\.10\.0/);
  assert.deepEqual([refused(draw()), sent, bar], [false, ["0.10.0", "0.10.0"], [confirmed]]);
  button(draw()).props.onClick(); await later();
  assert.deepEqual([sent.at(-1), bar.length], ["back", 2]);
});
